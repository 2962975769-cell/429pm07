from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
import logging
import uuid

from app.celery_app import celery
from app import db
from app.models import (
    Alert, AlertRecipient, SmartDevice, DeviceData,
    Elderly, Volunteer, VolunteerGroup, Grid, User
)
from app.utils.geo import calculate_distance, find_entities_in_radius
from app.utils.database import DatabaseContext

logger = logging.getLogger(__name__)


ALERT_TYPES_CONFIG = {
    'emergency_button': {
        'name': '一键呼叫',
        'level': 'critical',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': True
    },
    'fall_detection': {
        'name': '跌倒检测',
        'level': 'critical',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': True
    },
    'heart_rate_abnormal': {
        'name': '心率异常',
        'level': 'critical',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': True
    },
    'temperature_abnormal': {
        'name': '体温异常',
        'level': 'normal',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': False
    },
    'inactivity': {
        'name': '长时间无活动',
        'level': 'normal',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': False
    },
    'geofence_exit': {
        'name': '越界告警',
        'level': 'high',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': True
    },
    'battery_low': {
        'name': '低电量警告',
        'level': 'low',
        'notify_volunteers': False,
        'notify_family': False,
        'notify_leaders': True
    },
    'device_offline': {
        'name': '设备离线',
        'level': 'high',
        'notify_volunteers': True,
        'notify_family': True,
        'notify_leaders': True
    }
}


def _generate_alert_code() -> str:
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    unique_id = uuid.uuid4().hex[:6].upper()
    return f'ALT-{timestamp}-{unique_id}'


def _get_alert_config(alert_type: str) -> Dict[str, Any]:
    return ALERT_TYPES_CONFIG.get(alert_type, ALERT_TYPES_CONFIG['emergency_button'])


def _find_nearby_volunteers(
    target_lat: float,
    target_lon: float,
    radius_km: float = 5.0,
    limit: int = 10
) -> List[Tuple[Volunteer, float]]:
    all_volunteers = Volunteer.query.join(User).all()
    
    nearby_volunteers = []
    for volunteer in all_volunteers:
        user = volunteer.user
        if user.latitude and user.longitude:
            distance = calculate_distance(
                target_lat, target_lon,
                user.latitude, user.longitude
            )
            
            if distance <= radius_km:
                nearby_volunteers.append((volunteer, distance))
    
    nearby_volunteers.sort(key=lambda x: x[1])
    return nearby_volunteers[:limit]


@celery.task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    name='app.tasks.alert_tasks.process_alert'
)
def process_alert(
    self,
    device_id: int,
    device_data_id: Optional[int],
    alert_type: str
) -> Dict[str, Any]:
    logger.info(f"Processing alert: device_id={device_id}, type={alert_type}")
    
    try:
        device = SmartDevice.query.get(device_id)
        if not device:
            logger.error(f"Device not found: {device_id}")
            return {
                'status': 'error',
                'message': f'Device not found: {device_id}'
            }
        
        elderly = device.elderly
        if not elderly:
            logger.error(f"Elderly not found for device: {device_id}")
            return {
                'status': 'error',
                'message': f'Elderly not found for device: {device_id}'
            }
        
        alert_config = _get_alert_config(alert_type)
        
        device_data = None
        if device_data_id:
            device_data = DeviceData.query.get(device_data_id)
        
        alert_code = _generate_alert_code()
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly.id,
            device_id=device_id,
            alert_type=alert_type,
            alert_level=alert_config['level'],
            description=f"{elderly.user.full_name}触发了{alert_config['name']}告警",
            latitude=device_data.latitude if device_data else elderly.user.latitude,
            longitude=device_data.longitude if device_data else elderly.user.longitude,
            status='pending'
        )
        
        db.session.add(alert)
        db.session.flush()
        
        recipient_user_ids = set()
        recipients_data = []
        
        if alert_config['notify_volunteers']:
            if elderly.user.latitude and elderly.user.longitude:
                nearby_volunteers = _find_nearby_volunteers(
                    elderly.user.latitude,
                    elderly.user.longitude,
                    radius_km=5.0,
                    limit=5
                )
                
                for volunteer, distance in nearby_volunteers:
                    if volunteer.user.id not in recipient_user_ids:
                        recipient_user_ids.add(volunteer.user.id)
                        recipients_data.append({
                            'user_id': volunteer.user.id,
                            'recipient_type': 'volunteer'
                        })
        
        if alert_config['notify_leaders'] and elderly.grid_id:
            grid = Grid.query.get(elderly.grid_id)
            if grid:
                for group in grid.volunteer_groups.all():
                    if group.leader_id:
                        leader_volunteer = Volunteer.query.get(group.leader_id)
                        if leader_volunteer and leader_volunteer.user.id not in recipient_user_ids:
                            recipient_user_ids.add(leader_volunteer.user.id)
                            recipients_data.append({
                                'user_id': leader_volunteer.user.id,
                                'recipient_type': 'group_leader'
                            })
        
        if alert_config['notify_family'] and elderly.emergency_contact_phone:
            emergency_users = User.query.filter_by(
                phone=elderly.emergency_contact_phone
            ).all()
            
            for emergency_user in emergency_users:
                if emergency_user.id not in recipient_user_ids:
                    recipient_user_ids.add(emergency_user.id)
                    recipients_data.append({
                        'user_id': emergency_user.id,
                        'recipient_type': 'family'
                    })
        
        for recipient_data in recipients_data:
            recipient = AlertRecipient(
                alert_id=alert.id,
                user_id=recipient_data['user_id'],
                recipient_type=recipient_data['recipient_type'],
                notification_sent=False
            )
            db.session.add(recipient)
        
        db.session.commit()
        
        logger.info(f"Alert created: {alert_code} with {len(recipients_data)} recipients")
        
        for recipient_data in recipients_data:
            from app.tasks.notification_tasks import send_alert_notification
            send_alert_notification.delay(
                recipient_user_id=recipient_data['user_id'],
                alert_id=alert.id,
                recipient_type=recipient_data['recipient_type']
            )
        
        return {
            'status': 'success',
            'alert_code': alert_code,
            'alert_id': alert.id,
            'recipient_count': len(recipients_data)
        }
        
    except Exception as e:
        logger.error(f"Error processing alert: {str(e)}", exc_info=True)
        db.session.rollback()
        
        try:
            self.retry(exc=e)
        except self.MaxRetriesExceededError:
            logger.error(f"Max retries exceeded for alert processing")
            return {
                'status': 'error',
                'message': f'Alert processing failed after max retries: {str(e)}'
            }


@celery.task(
    name='app.tasks.alert_tasks.create_manual_alert'
)
def create_manual_alert(
    elderly_id: int,
    alert_type: str,
    triggered_by_id: Optional[int] = None,
    description: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None
) -> Dict[str, Any]:
    logger.info(f"Creating manual alert: elderly_id={elderly_id}, type={alert_type}")
    
    try:
        elderly = Elderly.query.get(elderly_id)
        if not elderly:
            return {
                'status': 'error',
                'message': f'Elderly not found: {elderly_id}'
            }
        
        alert_config = _get_alert_config(alert_type)
        alert_code = _generate_alert_code()
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly_id,
            triggered_by_id=triggered_by_id,
            alert_type=alert_type,
            alert_level=alert_config['level'],
            description=description or f"{elderly.user.full_name}触发了{alert_config['name']}告警",
            latitude=latitude or elderly.user.latitude,
            longitude=longitude or elderly.user.longitude,
            status='pending'
        )
        
        db.session.add(alert)
        db.session.flush()
        
        recipient_user_ids = set()
        recipients_data = []
        
        if elderly.user.latitude and elderly.user.longitude:
            nearby_volunteers = _find_nearby_volunteers(
                elderly.user.latitude,
                elderly.user.longitude,
                radius_km=5.0,
                limit=5
            )
            
            for volunteer, distance in nearby_volunteers:
                if volunteer.user.id not in recipient_user_ids:
                    recipient_user_ids.add(volunteer.user.id)
                    recipients_data.append({
                        'user_id': volunteer.user.id,
                        'recipient_type': 'volunteer'
                    })
        
        if elderly.grid_id:
            grid = Grid.query.get(elderly.grid_id)
            if grid:
                for group in grid.volunteer_groups.all():
                    if group.leader_id:
                        leader_volunteer = Volunteer.query.get(group.leader_id)
                        if leader_volunteer and leader_volunteer.user.id not in recipient_user_ids:
                            recipient_user_ids.add(leader_volunteer.user.id)
                            recipients_data.append({
                                'user_id': leader_volunteer.user.id,
                                'recipient_type': 'group_leader'
                            })
        
        if elderly.emergency_contact_phone:
            emergency_users = User.query.filter_by(
                phone=elderly.emergency_contact_phone
            ).all()
            
            for emergency_user in emergency_users:
                if emergency_user.id not in recipient_user_ids:
                    recipient_user_ids.add(emergency_user.id)
                    recipients_data.append({
                        'user_id': emergency_user.id,
                        'recipient_type': 'family'
                    })
        
        for recipient_data in recipients_data:
            recipient = AlertRecipient(
                alert_id=alert.id,
                user_id=recipient_data['user_id'],
                recipient_type=recipient_data['recipient_type'],
                notification_sent=False
            )
            db.session.add(recipient)
        
        db.session.commit()
        
        for recipient_data in recipients_data:
            from app.tasks.notification_tasks import send_alert_notification
            send_alert_notification.delay(
                recipient_user_id=recipient_data['user_id'],
                alert_id=alert.id,
                recipient_type=recipient_data['recipient_type']
            )
        
        return {
            'status': 'success',
            'alert_code': alert_code,
            'alert_id': alert.id,
            'recipient_count': len(recipients_data)
        }
        
    except Exception as e:
        logger.error(f"Error creating manual alert: {str(e)}", exc_info=True)
        db.session.rollback()
        return {
            'status': 'error',
            'message': str(e)
        }


@celery.task(
    name='app.tasks.alert_tasks.check_pending_alerts'
)
def check_pending_alerts() -> Dict[str, Any]:
    logger.info("Checking pending alerts")
    
    from datetime import timedelta
    
    threshold_time = datetime.utcnow() - timedelta(minutes=15)
    
    pending_alerts = Alert.query.filter(
        Alert.status == 'pending',
        Alert.created_at < threshold_time
    ).all()
    
    if pending_alerts:
        logger.warning(f"Found {len(pending_alerts)} pending alerts exceeding threshold")
        
        for alert in pending_alerts:
            from app.tasks.notification_tasks import send_escalation_notification
            send_escalation_notification.delay(alert.id)
    
    return {
        'status': 'completed',
        'pending_alerts_count': len(pending_alerts)
    }
