from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
import logging
import uuid

from app.celery_app import celery
from app import db
from app.models import (
    Alert, AlertRecipient, SmartDevice, DeviceData,
    Elderly, Volunteer, VolunteerGroup, Grid, User
)
from app.services.geo_service import get_geo_service
from app.services.config_center import get_config_center
from app.services.event_bus import get_event_bus, EventType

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
    },
    'anomaly_detected': {
        'name': '时序异常检测',
        'level': 'critical',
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


def _find_nearby_volunteers_optimized(
    latitude: float,
    longitude: float,
    grid_id: Optional[int] = None,
    radius_km: Optional[float] = None,
    limit: Optional[int] = None
) -> List[Tuple[Dict[str, Any], float]]:
    config_center = get_config_center()
    geo_config = config_center.get_effective_geo_config(grid_id)
    
    actual_radius = radius_km or geo_config.volunteer_search_radius_km
    actual_limit = limit or geo_config.max_nearby_volunteers
    
    try:
        geo_service = get_geo_service()
        results = geo_service.find_nearby_volunteers(
            latitude=latitude,
            longitude=longitude,
            radius_km=actual_radius,
            limit=actual_limit,
            sort_by_distance=True,
            only_leaders=False
        )
        
        logger.info(
            f"GEO index query: found {len(results)} volunteers "
            f"within {actual_radius}km"
        )
        
        return results
        
    except Exception as e:
        logger.warning(f"GEO service failed, falling back to database query: {e}")
        return _find_nearby_volunteers_db(latitude, longitude, actual_radius, actual_limit)


def _find_nearby_volunteers_db(
    latitude: float,
    longitude: float,
    radius_km: float,
    limit: int
) -> List[Tuple[Dict[str, Any], float]]:
    from app.utils.geo import calculate_distance
    
    all_volunteers = Volunteer.query.join(User).all()
    
    nearby_volunteers = []
    for volunteer in all_volunteers:
        user = volunteer.user
        if user.latitude and user.longitude:
            distance = calculate_distance(
                latitude, longitude,
                user.latitude, user.longitude
            )
            
            if distance <= radius_km:
                volunteer_data = {
                    'id': volunteer.id,
                    'user_id': user.id,
                    'name': user.full_name,
                    'phone': user.phone,
                    'is_leader': volunteer.is_leader,
                    'rating': volunteer.rating,
                    'grid_id': volunteer.group_id
                }
                nearby_volunteers.append((volunteer_data, distance))
    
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
        
        latitude = device_data.latitude if device_data else elderly.user.latitude
        longitude = device_data.longitude if device_data else elderly.user.longitude
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly.id,
            device_id=device_id,
            alert_type=alert_type,
            alert_level=alert_config['level'],
            description=f"{elderly.user.full_name}触发了{alert_config['name']}告警",
            latitude=latitude,
            longitude=longitude,
            status='pending'
        )
        
        db.session.add(alert)
        db.session.flush()
        
        recipient_user_ids = set()
        recipients_data = []
        
        if alert_config['notify_volunteers']:
            if latitude and longitude:
                nearby_volunteers = _find_nearby_volunteers_optimized(
                    latitude=latitude,
                    longitude=longitude,
                    grid_id=elderly.grid_id
                )
                
                for volunteer_data, distance in nearby_volunteers:
                    user_id = volunteer_data.get('user_id')
                    if user_id and user_id not in recipient_user_ids:
                        recipient_user_ids.add(user_id)
                        recipients_data.append({
                            'user_id': user_id,
                            'recipient_type': 'volunteer',
                            'distance': distance
                        })
        
        if alert_config['notify_leaders'] and elderly.grid_id:
            try:
                geo_service = get_geo_service()
                grid_config = geo_service.get_closest_grid(latitude, longitude) if latitude and longitude else None
                
                if grid_config:
                    grid_id = grid_config[0].get('id') if grid_config else elderly.grid_id
                    grid = Grid.query.get(grid_id)
                    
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
            except Exception as e:
                logger.warning(f"Failed to find leaders via GEO: {e}")
        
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
        
        try:
            event_bus = get_event_bus()
            event_bus.publish(
                EventType.ALERT_CREATED,
                data={
                    'alert_id': alert.id,
                    'alert_code': alert_code,
                    'alert_type': alert_type,
                    'alert_level': alert_config['level'],
                    'elderly_id': elderly.id,
                    'elderly_name': elderly.user.full_name,
                    'latitude': latitude,
                    'longitude': longitude,
                    'recipients': recipients_data
                },
                priority='high' if alert_config['level'] in ['critical', 'high'] else 'normal'
            )
        except Exception as e:
            logger.warning(f"Failed to publish alert event: {e}")
        
        if recipients_data:
            try:
                from celery import group
                from app.tasks.notification_tasks import send_alert_notification
                
                notification_tasks = group(
                    send_alert_notification.s(
                        recipient_user_id=recipient_data['user_id'],
                        alert_id=alert.id,
                        recipient_type=recipient_data['recipient_type']
                    ) for recipient_data in recipients_data
                )
                
                notification_tasks.delay()
                
                logger.info(f"Queued {len(recipients_data)} notification tasks via Celery Group")
                
            except Exception as e:
                logger.error(f"Failed to queue notification tasks: {e}")
                
                for recipient_data in recipients_data:
                    try:
                        from app.tasks.notification_tasks import send_alert_notification
                        send_alert_notification.delay(
                            recipient_user_id=recipient_data['user_id'],
                            alert_id=alert.id,
                            recipient_type=recipient_data['recipient_type']
                        )
                    except Exception:
                        pass
        
        return {
            'status': 'success',
            'alert_code': alert_code,
            'alert_id': alert.id,
            'recipient_count': len(recipients_data),
            'used_geo_index': True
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
        
        actual_latitude = latitude or elderly.user.latitude
        actual_longitude = longitude or elderly.user.longitude
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly_id,
            triggered_by_id=triggered_by_id,
            alert_type=alert_type,
            alert_level=alert_config['level'],
            description=description or f"{elderly.user.full_name}触发了{alert_config['name']}告警",
            latitude=actual_latitude,
            longitude=actual_longitude,
            status='pending'
        )
        
        db.session.add(alert)
        db.session.flush()
        
        recipient_user_ids = set()
        recipients_data = []
        
        if actual_latitude and actual_longitude:
            nearby_volunteers = _find_nearby_volunteers_optimized(
                latitude=actual_latitude,
                longitude=actual_longitude,
                grid_id=elderly.grid_id
            )
            
            for volunteer_data, distance in nearby_volunteers:
                user_id = volunteer_data.get('user_id')
                if user_id and user_id not in recipient_user_ids:
                    recipient_user_ids.add(user_id)
                    recipients_data.append({
                        'user_id': user_id,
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
        
        try:
            from celery import group
            from app.tasks.notification_tasks import send_alert_notification
            
            notification_tasks = group(
                send_alert_notification.s(
                    recipient_user_id=recipient_data['user_id'],
                    alert_id=alert.id,
                    recipient_type=recipient_data['recipient_type']
                ) for recipient_data in recipients_data
            )
            
            notification_tasks.delay()
            
        except Exception as e:
            logger.error(f"Failed to queue notification tasks: {e}")
        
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
    
    config_center = get_config_center()
    alert_config = config_center.get_alert_config()
    
    escalation_minutes = alert_config.escalation_minutes
    
    threshold_time = datetime.utcnow() - timedelta(minutes=escalation_minutes)
    
    pending_alerts = Alert.query.filter(
        Alert.status == 'pending',
        Alert.created_at < threshold_time
    ).all()
    
    if pending_alerts:
        logger.warning(f"Found {len(pending_alerts)} pending alerts exceeding threshold")
        
        try:
            from celery import group
            from app.tasks.notification_tasks import send_escalation_notification
            
            escalation_tasks = group(
                send_escalation_notification.s(alert.id) for alert in pending_alerts
            )
            
            escalation_tasks.delay()
            
            try:
                event_bus = get_event_bus()
                for alert in pending_alerts:
                    event_bus.publish(
                        EventType.ALERT_ESCALATED,
                        data={
                            'alert_id': alert.id,
                            'alert_code': alert.alert_code,
                            'alert_type': alert.alert_type,
                            'pending_minutes': escalation_minutes
                        },
                        priority='high'
                    )
            except Exception as e:
                logger.warning(f"Failed to publish escalation event: {e}")
            
        except Exception as e:
            logger.error(f"Failed to queue escalation tasks: {e}")
            
            for alert in pending_alerts:
                try:
                    from app.tasks.notification_tasks import send_escalation_notification
                    send_escalation_notification.delay(alert.id)
                except Exception:
                    pass
    
    return {
        'status': 'completed',
        'pending_alerts_count': len(pending_alerts),
        'escalation_threshold_minutes': escalation_minutes
    }
