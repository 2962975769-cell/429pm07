from datetime import datetime
from typing import Dict, Any, Optional, List
import logging

from app.celery_app import celery
from app import db
from app.models import SmartDevice, DeviceData, Elderly
from app.utils.database import DatabaseContext

logger = logging.getLogger(__name__)

VITAL_SIGN_TYPES = {
    'heart_rate': 'heart_rate',
    'temperature': 'temperature',
    'blood_pressure_systolic': 'blood_pressure_systolic',
    'blood_pressure_diastolic': 'blood_pressure_diastolic',
    'respiratory_rate': 'respiratory_rate',
    'heart_rate_abnormal': 'heart_rate',
    'temperature_abnormal': 'temperature',
}


def _get_timeseries_service():
    from app.timeseries.service import get_timeseries_service
    return get_timeseries_service()


def _analyze_vital_sign(
    data_type: str,
    numeric_value: Optional[float],
    device_id: int,
    elderly_id: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    if numeric_value is None:
        return None
    
    mapped_type = VITAL_SIGN_TYPES.get(data_type)
    if not mapped_type:
        return None
    
    try:
        ts_service = _get_timeseries_service()
        analysis_result = ts_service.analyze_vital_sign(
            sign_type=mapped_type,
            value=numeric_value,
            timestamp=datetime.utcnow().timestamp(),
            device_id=device_id,
            elderly_id=elderly_id
        )
        
        logger.debug(
            f"Timeseries analysis for {mapped_type}={numeric_value}: "
            f"is_anomaly={analysis_result.get('is_anomaly', False)}, "
            f"severity={analysis_result.get('severity')}"
        )
        
        return analysis_result
        
    except Exception as e:
        logger.warning(f"Failed to analyze vital sign: {e}")
        return None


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
        
        elderly = device.elderly
        elderly_id = elderly.id if elderly else None
        
        data_type = data.get('data_type', 'heartbeat')
        numeric_value = data.get('numeric_value')
        
        timeseries_analysis = None
        if numeric_value is not None:
            timeseries_analysis = _analyze_vital_sign(
                data_type=data_type,
                numeric_value=numeric_value,
                device_id=device.id,
                elderly_id=elderly_id
            )
        
        should_alert = (
            data.get('is_alert', False) and 
            device.is_alert_enabled
        )
        
        if timeseries_analysis:
            baseline_check = timeseries_analysis.get('baseline_check', {})
            if baseline_check.get('is_critical') and device.is_alert_enabled:
                logger.warning(
                    f"Critical baseline anomaly detected: {data_type}={numeric_value}, "
                    f"message={baseline_check.get('message')}"
                )
                should_alert = True
                
                if not data.get('is_alert'):
                    from app.tasks.alert_tasks import process_alert
                    process_alert.delay(
                        device_id=device.id,
                        device_data_id=device_data.id,
                        alert_type=data_type
                    )
        
        if should_alert and data.get('is_alert'):
            logger.info(f"Alert condition detected for device: {device_code}")
            
            from app.tasks.alert_tasks import process_alert
            process_alert.delay(
                device_id=device.id,
                device_data_id=device_data.id,
                alert_type=data_type
            )
        
        db.session.commit()
        
        logger.info(f"Device data processed successfully: {device_code}")
        
        result = {
            'status': 'success',
            'device_code': device_code,
            'data_id': device_data.id,
            'alert_triggered': should_alert
        }
        
        if timeseries_analysis:
            result['timeseries_analysis'] = {
                'is_anomaly': timeseries_analysis.get('is_anomaly', False),
                'severity': timeseries_analysis.get('severity'),
                'baseline_check': timeseries_analysis.get('baseline_check', {})
            }
        
        return result
        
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
