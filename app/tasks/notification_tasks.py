from datetime import datetime
from typing import Dict, Any, Optional
import logging

from app.celery_app import celery
from app import db
from app.models import Alert, AlertRecipient, User, Elderly

logger = logging.getLogger(__name__)


RECIPIENT_TYPE_NAMES = {
    'volunteer': '志愿者',
    'group_leader': '志愿小组长',
    'family': '家属',
    'admin': '管理员'
}


ALERT_LEVEL_NAMES = {
    'critical': '紧急',
    'high': '高',
    'normal': '普通',
    'low': '低'
}


ALERT_TYPE_NAMES = {
    'emergency_button': '一键呼叫',
    'fall_detection': '跌倒检测',
    'heart_rate_abnormal': '心率异常',
    'temperature_abnormal': '体温异常',
    'inactivity': '长时间无活动',
    'geofence_exit': '越界告警',
    'battery_low': '低电量警告',
    'device_offline': '设备离线'
}


def _get_alert_message(alert: Alert, recipient_type: str) -> str:
    elderly = alert.elderly
    user = elderly.user if elderly else None
    
    alert_type_name = ALERT_TYPE_NAMES.get(alert.alert_type, alert.alert_type)
    alert_level_name = ALERT_LEVEL_NAMES.get(alert.alert_level, alert.alert_level)
    recipient_type_name = RECIPIENT_TYPE_NAMES.get(recipient_type, recipient_type)
    
    if alert_level_name == '紧急':
        urgency_text = '【紧急】'
    elif alert_level_name == '高':
        urgency_text = '【重要】'
    else:
        urgency_text = ''
    
    message_parts = [
        f'{urgency_text}邻里互助平台告警通知',
        '',
        f'告警类型：{alert_type_name}',
        f'告警级别：{alert_level_name}',
        f'通知对象：{recipient_type_name}'
    ]
    
    if user:
        message_parts.extend([
            '',
            f'老人姓名：{user.full_name}',
            f'联系电话：{user.phone}',
        ])
        if user.address:
            message_parts.append(f'居住地址：{user.address}')
    
    if alert.description:
        message_parts.extend([
            '',
            f'告警描述：{alert.description}'
        ])
    
    message_parts.extend([
        '',
        f'告警时间：{alert.created_at.strftime("%Y-%m-%d %H:%M:%S")}',
        '',
        '请尽快确认并处理此告警！'
    ])
    
    return '\n'.join(message_parts)


def _get_escalation_message(alert: Alert) -> str:
    elderly = alert.elderly
    user = elderly.user if elderly else None
    
    alert_type_name = ALERT_TYPE_NAMES.get(alert.alert_type, alert.alert_type)
    alert_level_name = ALERT_LEVEL_NAMES.get(alert.alert_level, alert.alert_level)
    
    message_parts = [
        '【升级通知】告警未响应升级',
        '',
        f'告警类型：{alert_type_name}',
        f'告警级别：{alert_level_name}',
        '',
        '该告警已超过15分钟未被确认处理，',
        '请立即介入处理！'
    ]
    
    if user:
        message_parts.extend([
            '',
            f'老人姓名：{user.full_name}',
            f'联系电话：{user.phone}',
        ])
    
    message_parts.extend([
        '',
        f'原始告警时间：{alert.created_at.strftime("%Y-%m-%d %H:%M:%S")}',
    ])
    
    return '\n'.join(message_parts)


@celery.task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    name='app.tasks.notification_tasks.send_alert_notification'
)
def send_alert_notification(
    self,
    recipient_user_id: int,
    alert_id: int,
    recipient_type: str
) -> Dict[str, Any]:
    logger.info(
        f"Sending alert notification: user={recipient_user_id}, "
        f"alert={alert_id}, type={recipient_type}"
    )
    
    try:
        user = User.query.get(recipient_user_id)
        if not user:
            logger.warning(f"User not found: {recipient_user_id}")
            return {
                'status': 'error',
                'message': f'User not found: {recipient_user_id}'
            }
        
        alert = Alert.query.get(alert_id)
        if not alert:
            logger.warning(f"Alert not found: {alert_id}")
            return {
                'status': 'error',
                'message': f'Alert not found: {alert_id}'
            }
        
        message = _get_alert_message(alert, recipient_type)
        
        logger.info(
            f"Notification to {user.full_name} ({user.phone}):\n{message}"
        )
        
        notification_sent_at = datetime.utcnow()
        
        recipient = AlertRecipient.query.filter_by(
            alert_id=alert_id,
            user_id=recipient_user_id
        ).first()
        
        if recipient:
            recipient.notification_sent = True
            recipient.notification_sent_at = notification_sent_at
            db.session.commit()
        
        return {
            'status': 'success',
            'recipient_user_id': recipient_user_id,
            'alert_id': alert_id,
            'recipient_type': recipient_type,
            'sent_at': notification_sent_at.isoformat()
        }
        
    except Exception as e:
        logger.error(f"Error sending notification: {str(e)}", exc_info=True)
        db.session.rollback()
        
        try:
            self.retry(exc=e)
        except self.MaxRetriesExceededError:
            logger.error(f"Max retries exceeded for notification")
            return {
                'status': 'error',
                'message': f'Notification failed after max retries: {str(e)}'
            }


@celery.task(
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    name='app.tasks.notification_tasks.send_escalation_notification'
)
def send_escalation_notification(self, alert_id: int) -> Dict[str, Any]:
    logger.info(f"Sending escalation notification for alert: {alert_id}")
    
    try:
        alert = Alert.query.get(alert_id)
        if not alert:
            return {
                'status': 'error',
                'message': f'Alert not found: {alert_id}'
            }
        
        message = _get_escalation_message(alert)
        
        from app.models import Volunteer
        leaders = Volunteer.query.filter_by(is_leader=True).all()
        
        sent_count = 0
        for leader in leaders:
            leader_user = leader.user
            if leader_user:
                logger.info(
                    f"Escalation notification to leader {leader_user.full_name} "
                    f"({leader_user.phone}):\n{message}"
                )
                sent_count += 1
        
        return {
            'status': 'success',
            'alert_id': alert_id,
            'leaders_notified': sent_count
        }
        
    except Exception as e:
        logger.error(f"Error sending escalation notification: {str(e)}", exc_info=True)
        
        try:
            self.retry(exc=e)
        except self.MaxRetriesExceededError:
            return {
                'status': 'error',
                'message': f'Escalation failed: {str(e)}'
            }


@celery.task(
    name='app.tasks.notification_tasks.send_service_notification'
)
def send_service_notification(
    user_id: int,
    notification_type: str,
    context: Dict[str, Any]
) -> Dict[str, Any]:
    """
    发送服务相关的通知
    
    notification_type 可以是：
    - 'order_created': 订单创建
    - 'order_assigned': 订单已分配
    - 'order_completed': 订单已完成
    - 'service_reminder': 服务提醒
    """
    
    logger.info(
        f"Sending service notification: user={user_id}, "
        f"type={notification_type}"
    )
    
    try:
        user = User.query.get(user_id)
        if not user:
            return {
                'status': 'error',
                'message': f'User not found: {user_id}'
            }
        
        messages = {
            'order_created': '您的服务订单已创建，等待志愿者接单',
            'order_assigned': f"您的订单已分配给志愿者 {context.get('volunteer_name', '')}，电话：{context.get('volunteer_phone', '')}",
            'order_completed': '您的服务订单已完成，感谢您使用我们的服务',
            'service_reminder': f"服务提醒：您预约的{context.get('service_name', '')}服务将在{context.get('time', '')}开始"
        }
        
        message = messages.get(notification_type, '服务通知')
        
        logger.info(
            f"Service notification to {user.full_name} ({user.phone}): {message}"
        )
        
        return {
            'status': 'success',
            'user_id': user_id,
            'notification_type': notification_type
        }
        
    except Exception as e:
        logger.error(f"Error sending service notification: {str(e)}", exc_info=True)
        return {
            'status': 'error',
            'message': str(e)
        }


@celery.task(
    name='app.tasks.notification_tasks.batch_send_notifications'
)
def batch_send_notifications(notification_list: list) -> Dict[str, Any]:
    logger.info(f"Batch sending {len(notification_list)} notifications")
    
    results = []
    success_count = 0
    error_count = 0
    
    for notification in notification_list:
        try:
            result = send_alert_notification(
                recipient_user_id=notification.get('recipient_user_id'),
                alert_id=notification.get('alert_id'),
                recipient_type=notification.get('recipient_type', 'volunteer')
            )
            results.append(result)
            if result.get('status') == 'success':
                success_count += 1
            else:
                error_count += 1
        except Exception as e:
            logger.error(f"Error in batch notification: {str(e)}")
            results.append({
                'status': 'error',
                'message': str(e)
            })
            error_count += 1
    
    return {
        'status': 'completed',
        'total': len(notification_list),
        'success_count': success_count,
        'error_count': error_count
    }
