import redis
import json
from typing import Any, Dict, Optional, Callable, List
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
import threading
import logging
import uuid

logger = logging.getLogger(__name__)


class EventType(Enum):
    DEVICE_DATA_RECEIVED = 'device:data_received'
    DEVICE_ALERT_TRIGGERED = 'device:alert_triggered'
    DEVICE_OFFLINE = 'device:offline'
    DEVICE_LOW_BATTERY = 'device:low_battery'
    
    ALERT_CREATED = 'alert:created'
    ALERT_ACKNOWLEDGED = 'alert:acknowledged'
    ALERT_RESOLVED = 'alert:resolved'
    ALERT_ESCALATED = 'alert:escalated'
    
    NOTIFICATION_SENT = 'notification:sent'
    NOTIFICATION_FAILED = 'notification:failed'
    
    ORDER_CREATED = 'order:created'
    ORDER_ACCEPTED = 'order:accepted'
    ORDER_COMPLETED = 'order:completed'
    ORDER_CANCELLED = 'order:cancelled'
    
    VOLUNTEER_LOCATION_UPDATED = 'volunteer:location_updated'
    ELDERLY_LOCATION_UPDATED = 'elderly:location_updated'
    
    CONFIG_CHANGED = 'config:changed'
    GRID_CONFIG_CHANGED = 'grid_config:changed'
    
    TIMESERIES_ANOMALY_DETECTED = 'timeseries:anomaly_detected'
    TIMESERIES_TREND_CHANGED = 'timeseries:trend_changed'


@dataclass
class Event:
    event_type: str
    event_id: str
    timestamp: str
    data: Dict[str, Any]
    source: Optional[str] = None
    priority: str = 'normal'
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Event':
        return cls(
            event_type=data['event_type'],
            event_id=data['event_id'],
            timestamp=data['timestamp'],
            data=data['data'],
            source=data.get('source'),
            priority=data.get('priority', 'normal')
        )


class EventBus:
    CHANNEL_PREFIX = 'event:'
    
    def __init__(self, redis_url: str = 'redis://localhost:6379/0'):
        self.redis_client = redis.from_url(redis_url, decode_responses=True)
        self._subscribers: Dict[str, List[Callable]] = {}
        self._pubsub = None
        self._listener_thread: Optional[threading.Thread] = None
        self._listening: bool = False
    
    def _generate_event_id(self) -> str:
        return f"evt_{uuid.uuid4().hex[:16]}"
    
    def publish(
        self,
        event_type: EventType,
        data: Dict[str, Any],
        source: Optional[str] = None,
        priority: str = 'normal'
    ) -> Event:
        event = Event(
            event_type=event_type.value,
            event_id=self._generate_event_id(),
            timestamp=datetime.utcnow().isoformat() + 'Z',
            data=data,
            source=source,
            priority=priority
        )
        
        channel = f"{self.CHANNEL_PREFIX}{event_type.value}"
        message = json.dumps(event.to_dict(), ensure_ascii=False)
        
        try:
            subscribers_count = self.redis_client.publish(channel, message)
            logger.debug(
                f"Published event: {event_type.value} (id={event.event_id}), "
                f"subscribers={subscribers_count}"
            )
        except Exception as e:
            logger.error(f"Failed to publish event: {e}")
        
        return event
    
    def subscribe(
        self,
        event_type: EventType,
        callback: Callable[[Event], None]
    ):
        channel = f"{self.CHANNEL_PREFIX}{event_type.value}"
        
        if channel not in self._subscribers:
            self._subscribers[channel] = []
        
        self._subscribers[channel].append(callback)
        logger.debug(f"Subscribed to event: {event_type.value}")
    
    def unsubscribe(
        self,
        event_type: EventType,
        callback: Callable[[Event], None]
    ):
        channel = f"{self.CHANNEL_PREFIX}{event_type.value}"
        
        if channel in self._subscribers and callback in self._subscribers[channel]:
            self._subscribers[channel].remove(callback)
            logger.debug(f"Unsubscribed from event: {event_type.value}")
    
    def _handle_message(self, message: Dict):
        if message['type'] != 'message':
            return
        
        channel = message['channel']
        data = message['data']
        
        try:
            event_dict = json.loads(data)
            event = Event.from_dict(event_dict)
            
            if channel in self._subscribers:
                for callback in self._subscribers[channel]:
                    try:
                        callback(event)
                    except Exception as e:
                        logger.error(f"Error in event callback: {e}")
                        
        except json.JSONDecodeError:
            logger.error(f"Failed to parse event message: {data}")
    
    def start_listener(self):
        if self._listener_thread and self._listener_thread.is_alive():
            logger.warning("Event listener already running")
            return
        
        self._listening = True
        self._pubsub = self.redis_client.pubsub()
        
        channels = list(self._subscribers.keys())
        if channels:
            self._pubsub.subscribe(**{c: self._handle_message for c in channels})
        
        def listener_loop():
            while self._listening:
                try:
                    message = self._pubsub.get_message(timeout=1.0)
                    if message:
                        pass
                except Exception as e:
                    logger.error(f"Error in event listener: {e}")
        
        self._listener_thread = threading.Thread(target=listener_loop, daemon=True)
        self._listener_thread.start()
        logger.info("Event listener started")
    
    def stop_listener(self):
        self._listening = False
        if self._pubsub:
            self._pubsub.unsubscribe()
        if self._listener_thread:
            self._listener_thread.join(timeout=5)
        logger.info("Event listener stopped")


class EventHandlers:
    def __init__(self, event_bus: EventBus):
        self.event_bus = event_bus
        self._register_handlers()
    
    def _register_handlers(self):
        self.event_bus.subscribe(
            EventType.DEVICE_ALERT_TRIGGERED,
            self._on_device_alert
        )
        
        self.event_bus.subscribe(
            EventType.ALERT_CREATED,
            self._on_alert_created
        )
        
        self.event_bus.subscribe(
            EventType.VOLUNTEER_LOCATION_UPDATED,
            self._on_volunteer_location_updated
        )
        
        self.event_bus.subscribe(
            EventType.TIMESERIES_ANOMALY_DETECTED,
            self._on_anomaly_detected
        )
    
    def _on_device_alert(self, event: Event):
        logger.info(f"Handling device alert event: {event.event_id}")
        
        try:
            from app.tasks.alert_tasks import process_alert
            
            device_code = event.data.get('device_code')
            device_id = event.data.get('device_id')
            
            if device_id:
                process_alert.delay(
                    device_id=device_id,
                    device_data_id=event.data.get('device_data_id'),
                    alert_type=event.data.get('alert_type', 'emergency_button')
                )
        except Exception as e:
            logger.error(f"Error handling device alert: {e}")
    
    def _on_alert_created(self, event: Event):
        logger.info(f"Handling alert created event: {event.event_id}")
        
        try:
            from app.tasks.notification_tasks import send_alert_notification
            
            alert_id = event.data.get('alert_id')
            recipients = event.data.get('recipients', [])
            
            for recipient_data in recipients:
                send_alert_notification.delay(
                    recipient_user_id=recipient_data.get('user_id'),
                    alert_id=alert_id,
                    recipient_type=recipient_data.get('recipient_type', 'volunteer')
                )
        except Exception as e:
            logger.error(f"Error handling alert created: {e}")
    
    def _on_volunteer_location_updated(self, event: Event):
        logger.info(f"Handling volunteer location update: {event.event_id}")
        
        try:
            from app.services.geo_service import get_geo_service
            
            geo_service = get_geo_service()
            volunteer_id = event.data.get('volunteer_id')
            latitude = event.data.get('latitude')
            longitude = event.data.get('longitude')
            
            if volunteer_id and latitude and longitude:
                geo_service.update_volunteer_location(
                    volunteer_id=volunteer_id,
                    latitude=latitude,
                    longitude=longitude
                )
        except Exception as e:
            logger.error(f"Error handling volunteer location update: {e}")
    
    def _on_anomaly_detected(self, event: Event):
        logger.info(f"Handling anomaly detected: {event.event_id}")
        
        try:
            anomaly_type = event.data.get('anomaly_type')
            elderly_id = event.data.get('elderly_id')
            device_id = event.data.get('device_id')
            
            if anomaly_type == 'critical' and elderly_id:
                self.event_bus.publish(
                    EventType.DEVICE_ALERT_TRIGGERED,
                    data={
                        'device_id': device_id,
                        'elderly_id': elderly_id,
                        'alert_type': 'anomaly_detected',
                        'anomaly_details': event.data.get('details', {})
                    },
                    priority='high'
                )
        except Exception as e:
            logger.error(f"Error handling anomaly detected: {e}")


_event_bus_instance: Optional[EventBus] = None
_event_handlers_instance: Optional[EventHandlers] = None


def get_event_bus(redis_url: str = None) -> EventBus:
    global _event_bus_instance
    
    if _event_bus_instance is None:
        from flask import current_app
        if redis_url is None:
            try:
                redis_url = current_app.config.get('REDIS_URL', 'redis://localhost:6379/0')
            except RuntimeError:
                redis_url = 'redis://localhost:6379/0'
        
        _event_bus_instance = EventBus(redis_url)
    
    return _event_bus_instance


def init_event_handlers():
    global _event_handlers_instance
    
    if _event_handlers_instance is None:
        event_bus = get_event_bus()
        _event_handlers_instance = EventHandlers(event_bus)
    
    return _event_handlers_instance
