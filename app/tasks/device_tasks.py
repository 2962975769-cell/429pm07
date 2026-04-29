from datetime import datetime
from typing import Dict, Any, Optional
import logging

from app.celery_app import celery
from app import db
from app.models import SmartDevice, DeviceData, Elderly
from app.utils.database import DatabaseContext

logger = logging.getLogger(__name__)


@celery.task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    name='app.tasks.device_tasks.process_device_data'
)
def process_device_data(self, device_code: str, data: Dict[str, Any]) -> Dict[str, Any]:
    logger.info(f"Processing device data for: {device_code}")
    
    try:
        device = SmartDevice.query.filter_by(device_code=device_code).first()
        
        if not device:
            logger.warning(f"Device not found: {device_code}")
            return {
                'status': 'error',
                'message': f'Device not found: {device_code}'
            }
        
        if device.status != 'active':
            logger.warning(f"Device is not active: {device_code}")
            return {
                'status': 'error',
                'message': f'Device is not active: {device_code}'
            }
        
        device.last_heartbeat = datetime.utcnow()
        
        if 'battery_level' in data:
            device.battery_level = data.get('battery_level')
        
        device_data = DeviceData(
            device_id=device.id,
            data_type=data.get('data_type', 'heartbeat'),
            value=data.get('value'),
            numeric_value=data.get('numeric_value'),
            latitude=data.get('latitude'),
            longitude=data.get('longitude'),
            is_alert=data.get('is_alert', False),
            timestamp=datetime.utcnow()
        )
        
        db.session.add(device_data)
        db.session.flush()
        
        should_alert = (
            data.get('is_alert', False) and 
            device.is_alert_enabled
        )
        
        if should_alert:
            logger.info(f"Alert condition detected for device: {device_code}")
            
            from app.tasks.alert_tasks import process_alert
            process_alert.delay(
                device_id=device.id,
                device_data_id=device_data.id,
                alert_type=data.get('data_type', 'emergency')
            )
        
        db.session.commit()
        
        logger.info(f"Device data processed successfully: {device_code}")
        
        return {
            'status': 'success',
            'device_code': device_code,
            'data_id': device_data.id,
            'alert_triggered': should_alert
        }
        
    except Exception as e:
        logger.error(f"Error processing device data: {str(e)}", exc_info=True)
        db.session.rollback()
        
        try:
            self.retry(exc=e)
        except self.MaxRetriesExceededError:
            logger.error(f"Max retries exceeded for device data processing: {device_code}")
            return {
                'status': 'error',
                'message': f'Processing failed after max retries: {str(e)}'
            }


@celery.task(
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    name='app.tasks.device_tasks.batch_process_device_data'
)
def batch_process_device_data(self, device_data_list: list) -> Dict[str, Any]:
    logger.info(f"Batch processing {len(device_data_list)} device data entries")
    
    results = []
    success_count = 0
    error_count = 0
    
    for item in device_data_list:
        try:
            result = process_device_data(
                device_code=item.get('device_code'),
                data=item.get('data', {})
            )
            results.append(result)
            if result.get('status') == 'success':
                success_count += 1
            else:
                error_count += 1
        except Exception as e:
            logger.error(f"Error in batch processing: {str(e)}")
            results.append({
                'status': 'error',
                'device_code': item.get('device_code'),
                'message': str(e)
            })
            error_count += 1
    
    return {
        'status': 'completed',
        'total': len(device_data_list),
        'success_count': success_count,
        'error_count': error_count,
        'results': results
    }


@celery.task(
    name='app.tasks.device_tasks.check_device_health'
)
def check_device_health() -> Dict[str, Any]:
    logger.info("Running scheduled device health check")
    
    from datetime import timedelta
    
    threshold_time = datetime.utcnow() - timedelta(hours=1)
    
    offline_devices = SmartDevice.query.filter(
        SmartDevice.status == 'active',
        SmartDevice.last_heartbeat < threshold_time
    ).all()
    
    if offline_devices:
        logger.warning(f"Found {len(offline_devices)} potentially offline devices")
        
        for device in offline_devices:
            device.status = 'offline'
            
            if device.is_alert_enabled:
                from app.tasks.alert_tasks import process_alert
                process_alert.delay(
                    device_id=device.id,
                    device_data_id=None,
                    alert_type='device_offline'
                )
        
        db.session.commit()
    
    low_battery_devices = SmartDevice.query.filter(
        SmartDevice.status == 'active',
        SmartDevice.battery_level < 20.0
    ).all()
    
    if low_battery_devices:
        logger.warning(f"Found {len(low_battery_devices)} devices with low battery")
        
        for device in low_battery_devices:
            if device.is_alert_enabled:
                from app.tasks.alert_tasks import process_alert
                process_alert.delay(
                    device_id=device.id,
                    device_data_id=None,
                    alert_type='battery_low'
                )
    
    return {
        'status': 'completed',
        'offline_devices_found': len(offline_devices),
        'low_battery_devices_found': len(low_battery_devices)
    }


@celery.task(
    name='app.tasks.device_tasks.update_device_location'
)
def update_device_location(device_code: str, latitude: float, longitude: float) -> Dict[str, Any]:
    logger.info(f"Updating location for device: {device_code}")
    
    try:
        device = SmartDevice.query.filter_by(device_code=device_code).first()
        
        if not device:
            return {
                'status': 'error',
                'message': f'Device not found: {device_code}'
            }
        
        elderly = device.elderly
        if elderly:
            elderly_user = elderly.user
            if elderly_user:
                elderly_user.latitude = latitude
                elderly_user.longitude = longitude
        
        device_data = DeviceData(
            device_id=device.id,
            data_type='location_update',
            value=f'{latitude},{longitude}',
            numeric_value=None,
            latitude=latitude,
            longitude=longitude,
            is_alert=False,
            timestamp=datetime.utcnow()
        )
        
        db.session.add(device_data)
        db.session.commit()
        
        return {
            'status': 'success',
            'device_code': device_code,
            'latitude': latitude,
            'longitude': longitude
        }
        
    except Exception as e:
        logger.error(f"Error updating device location: {str(e)}", exc_info=True)
        db.session.rollback()
        return {
            'status': 'error',
            'message': str(e)
        }
