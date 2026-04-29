import redis
import json
from typing import Any, Dict, Optional, Callable, List
from dataclasses import dataclass, asdict, field
from datetime import datetime
from enum import Enum
import logging
import threading

logger = logging.getLogger(__name__)


class ConfigType(Enum):
    GEO_LOCATION = 'geo_location'
    ALERT_SETTINGS = 'alert_settings'
    NOTIFICATION_SETTINGS = 'notification_settings'
    SERVICE_PRICING = 'service_pricing'
    GRID_SETTINGS = 'grid_settings'
    CELERY_SETTINGS = 'celery_settings'
    SYSTEM_SETTINGS = 'system_settings'


@dataclass
class GeoLocationConfig:
    volunteer_search_radius_km: float = 5.0
    elderly_search_radius_km: float = 2.0
    max_nearby_volunteers: int = 10
    max_nearby_elderly: int = 50
    grid_search_radius_km: float = 50.0
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GeoLocationConfig':
        return cls(
            volunteer_search_radius_km=data.get('volunteer_search_radius_km', 5.0),
            elderly_search_radius_km=data.get('elderly_search_radius_km', 2.0),
            max_nearby_volunteers=data.get('max_nearby_volunteers', 10),
            max_nearby_elderly=data.get('max_nearby_elderly', 50),
            grid_search_radius_km=data.get('grid_search_radius_km', 50.0)
        )


@dataclass
class AlertSettingsConfig:
    alert_distance_threshold_km: float = 2.0
    max_recipients_per_alert: int = 10
    volunteer_search_priority: bool = True
    leader_notification_enabled: bool = True
    family_notification_enabled: bool = True
    escalation_minutes: int = 15
    critical_alert_auto_escalate: bool = True
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'AlertSettingsConfig':
        return cls(
            alert_distance_threshold_km=data.get('alert_distance_threshold_km', 2.0),
            max_recipients_per_alert=data.get('max_recipients_per_alert', 10),
            volunteer_search_priority=data.get('volunteer_search_priority', True),
            leader_notification_enabled=data.get('leader_notification_enabled', True),
            family_notification_enabled=data.get('family_notification_enabled', True),
            escalation_minutes=data.get('escalation_minutes', 15),
            critical_alert_auto_escalate=data.get('critical_alert_auto_escalate', True)
        )


@dataclass
class NotificationSettingsConfig:
    sms_enabled: bool = False
    sms_provider: str = 'aliyun'
    sms_template_id: str = ''
    push_enabled: bool = True
    email_enabled: bool = False
    smtp_host: str = ''
    smtp_port: int = 587
    batch_notification_enabled: bool = True
    batch_size: int = 50
    retry_attempts: int = 3
    retry_delay_seconds: int = 60
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'NotificationSettingsConfig':
        return cls(
            sms_enabled=data.get('sms_enabled', False),
            sms_provider=data.get('sms_provider', 'aliyun'),
            sms_template_id=data.get('sms_template_id', ''),
            push_enabled=data.get('push_enabled', True),
            email_enabled=data.get('email_enabled', False),
            smtp_host=data.get('smtp_host', ''),
            smtp_port=data.get('smtp_port', 587),
            batch_notification_enabled=data.get('batch_notification_enabled', True),
            batch_size=data.get('batch_size', 50),
            retry_attempts=data.get('retry_attempts', 3),
            retry_delay_seconds=data.get('retry_delay_seconds', 60)
        )


@dataclass
class GridDensityConfig:
    grid_id: int
    density_level: str = 'medium'
    volunteer_search_radius_km: float = 5.0
    max_nearby_volunteers: int = 10
    updated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())


class ConfigCenter:
    CONFIG_KEY_PREFIX = 'config:'
    GRID_CONFIG_PREFIX = 'grid_config:'
    VERSION_KEY = 'config:version'
    WATCHER_INTERVAL = 30
    
    def __init__(self, redis_url: str = 'redis://localhost:6379/0'):
        self.redis_client = redis.from_url(redis_url, decode_responses=True)
        self._configs: Dict[ConfigType, Any] = {}
        self._grid_configs: Dict[int, GridDensityConfig] = {}
        self._listeners: Dict[ConfigType, List[Callable]] = {}
        self._version: int = 0
        self._watcher_thread: Optional[threading.Thread] = None
        self._watcher_running: bool = False
        
        self._load_default_configs()
        self._load_from_redis()
    
    def _load_default_configs(self):
        self._configs[ConfigType.GEO_LOCATION] = GeoLocationConfig()
        self._configs[ConfigType.ALERT_SETTINGS] = AlertSettingsConfig()
        self._configs[ConfigType.NOTIFICATION_SETTINGS] = NotificationSettingsConfig()
    
    def _load_from_redis(self):
        try:
            version = self.redis_client.get(self.VERSION_KEY)
            if version:
                self._version = int(version)
            
            for config_type in ConfigType:
                key = f"{self.CONFIG_KEY_PREFIX}{config_type.value}"
                data = self.redis_client.get(key)
                if data:
                    try:
                        json_data = json.loads(data)
                        if config_type == ConfigType.GEO_LOCATION:
                            self._configs[config_type] = GeoLocationConfig.from_dict(json_data)
                        elif config_type == ConfigType.ALERT_SETTINGS:
                            self._configs[config_type] = AlertSettingsConfig.from_dict(json_data)
                        elif config_type == ConfigType.NOTIFICATION_SETTINGS:
                            self._configs[config_type] = NotificationSettingsConfig.from_dict(json_data)
                    except json.JSONDecodeError:
                        logger.warning(f"Invalid JSON in config: {key}")
            
            grid_keys = self.redis_client.keys(f"{self.GRID_CONFIG_PREFIX}*")
            for key in grid_keys:
                data = self.redis_client.get(key)
                if data:
                    try:
                        json_data = json.loads(data)
                        grid_id = int(key.split(':')[-1])
                        self._grid_configs[grid_id] = GridDensityConfig(
                            grid_id=grid_id,
                            density_level=json_data.get('density_level', 'medium'),
                            volunteer_search_radius_km=json_data.get('volunteer_search_radius_km', 5.0),
                            max_nearby_volunteers=json_data.get('max_nearby_volunteers', 10),
                            updated_at=json_data.get('updated_at', datetime.utcnow().isoformat())
                        )
                    except (json.JSONDecodeError, ValueError):
                        logger.warning(f"Invalid grid config: {key}")
            
            logger.info(f"ConfigCenter loaded from Redis, version: {self._version}")
            
        except Exception as e:
            logger.warning(f"Failed to load config from Redis: {e}")
    
    def _save_to_redis(self, config_type: ConfigType, config: Any):
        try:
            key = f"{self.CONFIG_KEY_PREFIX}{config_type.value}"
            data = json.dumps(config.to_dict(), ensure_ascii=False)
            self.redis_client.set(key, data)
            
            self._version += 1
            self.redis_client.set(self.VERSION_KEY, str(self._version))
            
            self._notify_listeners(config_type)
            
            logger.info(f"Config saved: {config_type.value}, version: {self._version}")
            
        except Exception as e:
            logger.error(f"Failed to save config to Redis: {e}")
    
    def get_geo_config(self) -> GeoLocationConfig:
        return self._configs.get(ConfigType.GEO_LOCATION, GeoLocationConfig())
    
    def get_alert_config(self) -> AlertSettingsConfig:
        return self._configs.get(ConfigType.ALERT_SETTINGS, AlertSettingsConfig())
    
    def get_notification_config(self) -> NotificationSettingsConfig:
        return self._configs.get(ConfigType.NOTIFICATION_SETTINGS, NotificationSettingsConfig())
    
    def set_geo_config(self, config: GeoLocationConfig):
        self._configs[ConfigType.GEO_LOCATION] = config
        self._save_to_redis(ConfigType.GEO_LOCATION, config)
    
    def set_alert_config(self, config: AlertSettingsConfig):
        self._configs[ConfigType.ALERT_SETTINGS] = config
        self._save_to_redis(ConfigType.ALERT_SETTINGS, config)
    
    def set_notification_config(self, config: NotificationSettingsConfig):
        self._configs[ConfigType.NOTIFICATION_SETTINGS] = config
        self._save_to_redis(ConfigType.NOTIFICATION_SETTINGS, config)
    
    def get_grid_config(self, grid_id: int) -> GridDensityConfig:
        if grid_id in self._grid_configs:
            return self._grid_configs[grid_id]
        
        return GridDensityConfig(
            grid_id=grid_id,
            density_level='medium',
            volunteer_search_radius_km=self.get_geo_config().volunteer_search_radius_km,
            max_nearby_volunteers=self.get_geo_config().max_nearby_volunteers
        )
    
    def set_grid_config(self, grid_id: int, density_level: str) -> GridDensityConfig:
        density_settings = {
            'very_high': {
                'radius_km': 2.0,
                'max_volunteers': 5
            },
            'high': {
                'radius_km': 3.0,
                'max_volunteers': 8
            },
            'medium': {
                'radius_km': 5.0,
                'max_volunteers': 10
            },
            'low': {
                'radius_km': 8.0,
                'max_volunteers': 15
            },
            'very_low': {
                'radius_km': 10.0,
                'max_volunteers': 20
            }
        }
        
        settings = density_settings.get(density_level, density_settings['medium'])
        
        config = GridDensityConfig(
            grid_id=grid_id,
            density_level=density_level,
            volunteer_search_radius_km=settings['radius_km'],
            max_nearby_volunteers=settings['max_volunteers'],
            updated_at=datetime.utcnow().isoformat()
        )
        
        self._grid_configs[grid_id] = config
        
        try:
            key = f"{self.GRID_CONFIG_PREFIX}{grid_id}"
            data = json.dumps({
                'grid_id': grid_id,
                'density_level': density_level,
                'volunteer_search_radius_km': settings['radius_km'],
                'max_nearby_volunteers': settings['max_volunteers'],
                'updated_at': datetime.utcnow().isoformat()
            }, ensure_ascii=False)
            self.redis_client.set(key, data)
            logger.info(f"Grid config saved: grid_id={grid_id}, density={density_level}")
        except Exception as e:
            logger.error(f"Failed to save grid config: {e}")
        
        return config
    
    def get_effective_geo_config(self, grid_id: Optional[int] = None) -> GeoLocationConfig:
        base_config = self.get_geo_config()
        
        if grid_id and grid_id in self._grid_configs:
            grid_config = self._grid_configs[grid_id]
            return GeoLocationConfig(
                volunteer_search_radius_km=grid_config.volunteer_search_radius_km,
                elderly_search_radius_km=base_config.elderly_search_radius_km,
                max_nearby_volunteers=grid_config.max_nearby_volunteers,
                max_nearby_elderly=base_config.max_nearby_elderly,
                grid_search_radius_km=base_config.grid_search_radius_km
            )
        
        return base_config
    
    def add_listener(self, config_type: ConfigType, callback: Callable):
        if config_type not in self._listeners:
            self._listeners[config_type] = []
        self._listeners[config_type].append(callback)
    
    def remove_listener(self, config_type: ConfigType, callback: Callable):
        if config_type in self._listeners and callback in self._listeners[config_type]:
            self._listeners[config_type].remove(callback)
    
    def _notify_listeners(self, config_type: ConfigType):
        if config_type in self._listeners:
            config = self._configs.get(config_type)
            for callback in self._listeners[config_type]:
                try:
                    callback(config)
                except Exception as e:
                    logger.error(f"Error in config listener: {e}")
    
    def start_watcher(self):
        if self._watcher_thread and self._watcher_thread.is_alive():
            logger.warning("Config watcher already running")
            return
        
        self._watcher_running = True
        
        def watcher_loop():
            while self._watcher_running:
                try:
                    version = self.redis_client.get(self.VERSION_KEY)
                    if version and int(version) != self._version:
                        logger.info(f"Config changed, reloading... old={self._version}, new={version}")
                        self._load_from_redis()
                    
                    import time
                    time.sleep(self.WATCHER_INTERVAL)
                except Exception as e:
                    logger.error(f"Error in config watcher: {e}")
                    import time
                    time.sleep(self.WATCHER_INTERVAL)
        
        self._watcher_thread = threading.Thread(target=watcher_loop, daemon=True)
        self._watcher_thread.start()
        logger.info("Config watcher started")
    
    def stop_watcher(self):
        self._watcher_running = False
        if self._watcher_thread:
            self._watcher_thread.join(timeout=5)
        logger.info("Config watcher stopped")
    
    def get_all_configs(self) -> Dict[str, Any]:
        return {
            'version': self._version,
            'geo_location': self._configs[ConfigType.GEO_LOCATION].to_dict() if ConfigType.GEO_LOCATION in self._configs else None,
            'alert_settings': self._configs[ConfigType.ALERT_SETTINGS].to_dict() if ConfigType.ALERT_SETTINGS in self._configs else None,
            'notification_settings': self._configs[ConfigType.NOTIFICATION_SETTINGS].to_dict() if ConfigType.NOTIFICATION_SETTINGS in self._configs else None,
            'grid_configs': {grid_id: {
                'density_level': cfg.density_level,
                'volunteer_search_radius_km': cfg.volunteer_search_radius_km,
                'max_nearby_volunteers': cfg.max_nearby_volunteers,
                'updated_at': cfg.updated_at
            } for grid_id, cfg in self._grid_configs.items()}
        }


_config_center_instance: Optional[ConfigCenter] = None


def get_config_center(redis_url: str = None) -> ConfigCenter:
    global _config_center_instance
    
    if _config_center_instance is None:
        from flask import current_app
        if redis_url is None:
            try:
                redis_url = current_app.config.get('REDIS_URL', 'redis://localhost:6379/0')
            except RuntimeError:
                redis_url = 'redis://localhost:6379/0'
        
        _config_center_instance = ConfigCenter(redis_url)
    
    return _config_center_instance
