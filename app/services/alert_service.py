from datetime import datetime
import uuid
from typing import List, Optional, Tuple

from app.models import (
    Alert, AlertRecipient, SmartDevice, DeviceData,
    Elderly, Volunteer, VolunteerGroup, Grid, User
)
from app.utils.geo import calculate_distance, find_entities_in_radius


class AlertService:
    ALERT_TYPES = {
        'emergency_button': '一键呼叫',
        'fall_detection': '跌倒检测',
        'heart_rate_abnormal': '心率异常',
        'temperature_abnormal': '体温异常',
        'inactivity': '长时间无活动',
        'geofence_exit': '越界告警',
        'battery_low': '低电量警告',
        'device_offline': '设备离线'
    }
    
    ALERT_LEVELS = {
        'critical': '紧急',
        'high': '高',
        'normal': '普通',
        'low': '低'
    }
    
    def __init__(self, db_session):
        self.db = db_session
    
    def create_alert_from_device(
        self, 
        device: SmartDevice, 
        device_data: DeviceData
    ) -> Optional[Alert]:
        elderly = device.elderly
        if not elderly:
            return None
        
        alert_type = self._determine_alert_type(device_data)
        alert_level = self._determine_alert_level(alert_type)
        
        alert_code = self._generate_alert_code()
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly.id,
            device_id=device.id,
            alert_type=alert_type,
            alert_level=alert_level,
            description=self._generate_alert_description(alert_type, elderly),
            latitude=device_data.latitude or elderly.user.latitude,
            longitude=device_data.longitude or elderly.user.longitude,
            status='pending'
        )
        
        self.db.session.add(alert)
        self.db.session.flush()
        
        self._create_alert_recipients(alert, elderly)
        
        self.db.session.commit()
        
        self._notify_recipients(alert)
        
        return alert
    
    def create_manual_alert(
        self,
        elderly_id: int,
        alert_type: str,
        triggered_by_id: int = None,
        description: str = None,
        latitude: float = None,
        longitude: float = None
    ) -> Optional[Alert]:
        elderly = Elderly.query.get(elderly_id)
        if not elderly:
            return None
        
        alert_level = self._determine_alert_level(alert_type)
        alert_code = self._generate_alert_code()
        
        alert = Alert(
            alert_code=alert_code,
            elderly_id=elderly_id,
            triggered_by_id=triggered_by_id,
            alert_type=alert_type,
            alert_level=alert_level,
            description=description or self._generate_alert_description(alert_type, elderly),
            latitude=latitude or elderly.user.latitude,
            longitude=longitude or elderly.user.longitude,
            status='pending'
        )
        
        self.db.session.add(alert)
        self.db.session.flush()
        
        self._create_alert_recipients(alert, elderly)
        
        self.db.session.commit()
        
        self._notify_recipients(alert)
        
        return alert
    
    def _generate_alert_code(self) -> str:
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        unique_id = uuid.uuid4().hex[:6].upper()
        return f'ALT-{timestamp}-{unique_id}'
    
    def _determine_alert_type(self, device_data: DeviceData) -> str:
        data_type = device_data.data_type
        
        type_mapping = {
            'emergency': 'emergency_button',
            'fall': 'fall_detection',
            'heart_rate': 'heart_rate_abnormal',
            'temperature': 'temperature_abnormal',
            'inactivity': 'inactivity',
            'geofence': 'geofence_exit',
            'battery': 'battery_low',
            'offline': 'device_offline'
        }
        
        for key, value in type_mapping.items():
            if key in data_type.lower():
                return value
        
        return 'emergency_button'
    
    def _determine_alert_level(self, alert_type: str) -> str:
        critical_alerts = ['emergency_button', 'fall_detection', 'heart_rate_abnormal']
        high_alerts = ['geofence_exit', 'device_offline']
        normal_alerts = ['inactivity', 'temperature_abnormal']
        
        if alert_type in critical_alerts:
            return 'critical'
        elif alert_type in high_alerts:
            return 'high'
        elif alert_type in normal_alerts:
            return 'normal'
        else:
            return 'low'
    
    def _generate_alert_description(self, alert_type: str, elderly: Elderly) -> str:
        alert_name = self.ALERT_TYPES.get(alert_type, '未知告警')
        user_name = elderly.user.full_name if elderly.user else '未知用户'
        return f'{user_name}触发了{alert_name}告警'
    
    def _create_alert_recipients(self, alert: Alert, elderly: Elderly):
        recipients = []
        
        if elderly.user and elderly.user.latitude and elderly.user.longitude:
            nearby_volunteers = self._find_nearby_volunteers(
                elderly.user.latitude,
                elderly.user.longitude,
                radius_km=5.0
            )
            
            for volunteer, distance in nearby_volunteers[:5]:
                recipient = AlertRecipient(
                    alert_id=alert.id,
                    user_id=volunteer.user.id,
                    recipient_type='volunteer',
                    notification_sent=False
                )
                self.db.session.add(recipient)
                recipients.append(recipient)
        
        if elderly.grid_id:
            grid = Grid.query.get(elderly.grid_id)
            if grid:
                for group in grid.volunteer_groups.all():
                    if group.leader_id:
                        leader_volunteer = Volunteer.query.get(group.leader_id)
                        if leader_volunteer:
                            existing = any(
                                r.user_id == leader_volunteer.user.id for r in recipients
                            )
                            if not existing:
                                recipient = AlertRecipient(
                                    alert_id=alert.id,
                                    user_id=leader_volunteer.user.id,
                                    recipient_type='group_leader',
                                    notification_sent=False
                                )
                                self.db.session.add(recipient)
                                recipients.append(recipient)
        
        if elderly.emergency_contact_name and elderly.emergency_contact_phone:
            emergency_users = User.query.filter_by(
                phone=elderly.emergency_contact_phone
            ).all()
            
            for emergency_user in emergency_users:
                existing = any(
                    r.user_id == emergency_user.id for r in recipients
                )
                if not existing:
                    recipient = AlertRecipient(
                        alert_id=alert.id,
                        user_id=emergency_user.id,
                        recipient_type='family',
                        notification_sent=False
                    )
                    self.db.session.add(recipient)
                    recipients.append(recipient)
        
        return recipients
    
    def _find_nearby_volunteers(
        self, 
        target_lat: float, 
        target_lon: float,
        radius_km: float = 5.0
    ) -> List[Tuple[Volunteer, float]]:
        all_volunteers = Volunteer.query.join(User).all()
        
        def get_volunteer_coords(volunteer):
            return volunteer.user.latitude, volunteer.user.longitude
        
        nearby_volunteers = find_entities_in_radius(
            target_lat, target_lon,
            all_volunteers,
            get_volunteer_coords,
            radius_km
        )
        
        nearby_volunteers.sort(key=lambda x: x[1])
        
        return nearby_volunteers
    
    def _notify_recipients(self, alert: Alert):
        recipients = AlertRecipient.query.filter_by(alert_id=alert.id).all()
        
        for recipient in recipients:
            self._send_notification(recipient, alert)
            recipient.notification_sent = True
            recipient.notification_sent_at = datetime.utcnow()
        
        self.db.session.commit()
    
    def _send_notification(self, recipient: AlertRecipient, alert: Alert):
        user = User.query.get(recipient.user_id)
        if not user:
            return
        
        print(f"[通知发送] 向 {user.full_name} ({user.phone}) 发送告警: {alert.alert_code}")
        print(f"[告警信息] 类型: {self.ALERT_TYPES.get(alert.alert_type, alert.alert_type)}")
        print(f"[告警信息] 级别: {self.ALERT_LEVELS.get(alert.alert_level, alert.alert_level)}")
        print(f"[告警信息] 描述: {alert.description}")
        
        return True
    
    def acknowledge_alert(
        self, 
        alert_id: int, 
        user_id: int
    ) -> Optional[Alert]:
        alert = Alert.query.get(alert_id)
        if not alert:
            return None
        
        recipient = AlertRecipient.query.filter_by(
            alert_id=alert_id,
            user_id=user_id
        ).first()
        
        if recipient:
            recipient.acknowledged = True
            recipient.acknowledged_at = datetime.utcnow()
        
        if alert.status == 'pending':
            alert.status = 'acknowledged'
            alert.acknowledged_at = datetime.utcnow()
            alert.acknowledged_by_id = user_id
        
        self.db.session.commit()
        
        return alert
    
    def resolve_alert(
        self,
        alert_id: int,
        user_id: int,
        resolution_notes: str = None
    ) -> Optional[Alert]:
        alert = Alert.query.get(alert_id)
        if not alert:
            return None
        
        alert.status = 'resolved'
        alert.resolved_at = datetime.utcnow()
        alert.acknowledged_by_id = user_id
        
        if resolution_notes:
            alert.resolution_notes = resolution_notes
        
        self.db.session.commit()
        
        return alert
    
    def get_alert_statistics(self, elderly_id: int = None):
        query = Alert.query
        
        if elderly_id:
            query = query.filter_by(elderly_id=elderly_id)
        
        total = query.count()
        
        stats = {
            'total': total,
            'by_status': {},
            'by_type': {},
            'by_level': {}
        }
        
        from sqlalchemy import func
        
        status_stats = query.with_entities(
            Alert.status, func.count(Alert.id)
        ).group_by(Alert.status).all()
        
        for status, count in status_stats:
            stats['by_status'][status] = count
        
        type_stats = query.with_entities(
            Alert.alert_type, func.count(Alert.id)
        ).group_by(Alert.alert_type).all()
        
        for alert_type, count in type_stats:
            stats['by_type'][alert_type] = count
        
        level_stats = query.with_entities(
            Alert.alert_level, func.count(Alert.id)
        ).group_by(Alert.alert_level).all()
        
        for level, count in level_stats:
            stats['by_level'][level] = count
        
        return stats
