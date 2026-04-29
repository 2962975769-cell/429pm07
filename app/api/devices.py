from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
import logging

from app import db
from app.models import SmartDevice, DeviceData, Elderly, User, Alert
from app.utils.response import ApiResponseBuilder, ApiResponse
from app.utils.exceptions import (
    NotFoundException,
    ForbiddenException,
    BadRequestException,
    ConflictException
)
from app.utils.database import DatabaseContext, execute_db_operation

devices = Blueprint('devices', __name__)
logger = logging.getLogger(__name__)
db_context = DatabaseContext(db)


@devices.route('', methods=['GET'])
@jwt_required()
def get_all_devices():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user:
        raise NotFoundException(message='用户不存在')
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    device_type = request.args.get('device_type')
    status = request.args.get('status')
    elderly_id = request.args.get('elderly_id', type=int)
    
    query = SmartDevice.query
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
        if elderly:
            query = query.filter_by(elderly_id=elderly.id)
    elif elderly_id and (user.role in ['admin', 'volunteer']):
        query = query.filter_by(elderly_id=elderly_id)
    
    if device_type:
        query = query.filter_by(device_type=device_type)
    if status:
        query = query.filter_by(status=status)
    
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    
    devices_data = []
    for device in pagination.items:
        elderly = device.elderly
        device_data = {
            'id': device.id,
            'device_code': device.device_code,
            'device_type': device.device_type,
            'name': device.name,
            'location': device.location,
            'status': device.status,
            'battery_level': device.battery_level,
            'last_heartbeat': device.last_heartbeat.isoformat() if device.last_heartbeat else None,
            'is_alert_enabled': device.is_alert_enabled,
            'elderly': {
                'id': elderly.id,
                'user_id': elderly.user.id,
                'full_name': elderly.user.full_name,
                'phone': elderly.user.phone
            } if elderly else None,
            'created_at': device.created_at.isoformat()
        }
        devices_data.append(device_data)
    
    return ApiResponseBuilder.paginated(
        items=devices_data,
        total=pagination.total,
        page=page,
        per_page=per_page,
        pages=pagination.pages
    ).to_json(), 200


@devices.route('/<int:device_id>', methods=['GET'])
@jwt_required()
def get_device(device_id):
    device = SmartDevice.query.get(device_id)
    if not device:
        raise NotFoundException(message=f'设备不存在: {device_id}')
    
    elderly = device.elderly
    device_data = {
        'id': device.id,
        'device_code': device.device_code,
        'device_type': device.device_type,
        'name': device.name,
        'location': device.location,
        'status': device.status,
        'battery_level': device.battery_level,
        'last_heartbeat': device.last_heartbeat.isoformat() if device.last_heartbeat else None,
        'is_alert_enabled': device.is_alert_enabled,
        'elderly': {
            'id': elderly.id,
            'user_id': elderly.user.id,
            'full_name': elderly.user.full_name,
            'phone': elderly.user.phone
        } if elderly else None,
        'created_at': device.created_at.isoformat()
    }
    
    recent_data = DeviceData.query.filter_by(device_id=device.id).order_by(
        DeviceData.timestamp.desc()
    ).limit(20).all()
    
    data_list = []
    for data in recent_data:
        data_list.append({
            'id': data.id,
            'data_type': data.data_type,
            'value': data.value,
            'numeric_value': data.numeric_value,
            'latitude': data.latitude,
            'longitude': data.longitude,
            'is_alert': data.is_alert,
            'timestamp': data.timestamp.isoformat()
        })
    device_data['recent_data'] = data_list
    
    return ApiResponseBuilder.success(data=device_data).to_json(), 200


@devices.route('', methods=['POST'])
@jwt_required()
def register_device():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user or user.role not in ['admin', 'volunteer']:
        raise ForbiddenException(message='权限不足')
    
    data = request.get_json()
    
    if not data:
        raise BadRequestException(message='缺少请求数据')
    
    required_fields = ['device_code', 'device_type', 'elderly_id']
    for field in required_fields:
        if field not in data:
            raise BadRequestException(message=f'缺少必要参数: {field}')
    
    if SmartDevice.query.filter_by(device_code=data['device_code']).first():
        raise ConflictException(message='设备代码已存在')
    
    elderly = Elderly.query.get(data['elderly_id'])
    if not elderly:
        raise NotFoundException(message=f'老人不存在: {data["elderly_id"]}')
    
    def create_device():
        device = SmartDevice(
            device_code=data['device_code'],
            device_type=data['device_type'],
            elderly_id=data['elderly_id'],
            name=data.get('name'),
            location=data.get('location'),
            is_alert_enabled=data.get('is_alert_enabled', True)
        )
        db.session.add(device)
        db.session.flush()
        return device
    
    result = execute_db_operation(db, create_device, commit=True)
    
    if not result.success:
        logger.error(f"Failed to register device: {result.error}")
        raise BadRequestException(message=f'设备注册失败: {str(result.error)}')
    
    device = result.data
    
    logger.info(f"Device registered successfully: {device.device_code}")
    
    return ApiResponseBuilder.created(
        data={
            'id': device.id,
            'device_code': device.device_code,
            'device_type': device.device_type
        },
        message='设备注册成功'
    ).to_json(), 201


@devices.route('/<int:device_id>', methods=['PUT'])
@jwt_required()
def update_device(device_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user or user.role not in ['admin', 'volunteer']:
        raise ForbiddenException(message='权限不足')
    
    device = SmartDevice.query.get(device_id)
    if not device:
        raise NotFoundException(message=f'设备不存在: {device_id}')
    
    data = request.get_json() or {}
    
    def update():
        if 'name' in data:
            device.name = data['name']
        if 'location' in data:
            device.location = data['location']
        if 'status' in data:
            device.status = data['status']
        if 'is_alert_enabled' in data:
            device.is_alert_enabled = data['is_alert_enabled']
        return device
    
    result = execute_db_operation(db, update, commit=True)
    
    if not result.success:
        logger.error(f"Failed to update device {device_id}: {result.error}")
        raise BadRequestException(message=f'设备更新失败: {str(result.error)}')
    
    logger.info(f"Device updated successfully: {device_id}")
    
    return ApiResponseBuilder.success(message='设备更新成功').to_json(), 200


@devices.route('/report', methods=['POST'])
def report_device_data():
    data = request.get_json()
    
    if not data or 'device_code' not in data:
        raise BadRequestException(message='缺少设备代码')
    
    device_code = data['device_code']
    device = SmartDevice.query.filter_by(device_code=device_code).first()
    
    if not device:
        raise NotFoundException(message=f'设备不存在: {device_code}')
    
    if device.status != 'active':
        raise BadRequestException(message='设备未激活')
    
    from app.tasks.device_tasks import process_device_data
    
    task = process_device_data.delay(
        device_code=device_code,
        data=data
    )
    
    is_alert = data.get('is_alert', False) and device.is_alert_enabled
    
    logger.info(
        f"Device data report received: {device_code}, "
        f"is_alert: {is_alert}, task_id: {task.id}"
    )
    
    response_data = {
        'task_id': task.id,
        'status': 'processing',
        'is_alert': is_alert
    }
    
    if is_alert:
        return ApiResponseBuilder.success(
            data=response_data,
            message='数据上报成功，已触发预警处理'
        ).to_json(), 202
    else:
        return ApiResponseBuilder.success(
            data=response_data,
            message='数据上报成功'
        ).to_json(), 202


@devices.route('/batch-report', methods=['POST'])
def batch_report_device_data():
    data = request.get_json()
    
    if not data or 'devices' not in data:
        raise BadRequestException(message='缺少设备数据')
    
    devices_data = data['devices']
    
    if not isinstance(devices_data, list):
        raise BadRequestException(message='设备数据格式错误，应为数组')
    
    from app.tasks.device_tasks import batch_process_device_data
    
    task = batch_process_device_data.delay(devices_data)
    
    logger.info(
        f"Batch device data report received, "
        f"count: {len(devices_data)}, task_id: {task.id}"
    )
    
    return ApiResponseBuilder.success(
        data={
            'task_id': task.id,
            'status': 'processing',
            'count': len(devices_data)
        },
        message='批量数据上报成功，正在处理中'
    ).to_json(), 202


@devices.route('/<int:device_id>/data', methods=['GET'])
@jwt_required()
def get_device_data(device_id):
    device = SmartDevice.query.get(device_id)
    if not device:
        raise NotFoundException(message=f'设备不存在: {device_id}')
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    data_type = request.args.get('data_type')
    start_time = request.args.get('start_time')
    end_time = request.args.get('end_time')
    
    query = DeviceData.query.filter_by(device_id=device.id)
    
    if data_type:
        query = query.filter_by(data_type=data_type)
    
    if start_time:
        try:
            start_datetime = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
            query = query.filter(DeviceData.timestamp >= start_datetime)
        except ValueError:
            pass
    
    if end_time:
        try:
            end_datetime = datetime.fromisoformat(end_time.replace('Z', '+00:00'))
            query = query.filter(DeviceData.timestamp <= end_datetime)
        except ValueError:
            pass
    
    pagination = query.order_by(DeviceData.timestamp.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    data_list = []
    for data in pagination.items:
        data_list.append({
            'id': data.id,
            'data_type': data.data_type,
            'value': data.value,
            'numeric_value': data.numeric_value,
            'latitude': data.latitude,
            'longitude': data.longitude,
            'is_alert': data.is_alert,
            'timestamp': data.timestamp.isoformat()
        })
    
    return ApiResponseBuilder.paginated(
        items=data_list,
        total=pagination.total,
        page=page,
        per_page=per_page,
        pages=pagination.pages
    ).to_json(), 200


@devices.route('/<int:device_id>/toggle-alert', methods=['POST'])
@jwt_required()
def toggle_device_alert(device_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user or user.role not in ['admin', 'volunteer', 'elderly']:
        raise ForbiddenException(message='权限不足')
    
    device = SmartDevice.query.get(device_id)
    if not device:
        raise NotFoundException(message=f'设备不存在: {device_id}')
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
        if elderly and device.elderly_id != elderly.id:
            raise ForbiddenException(message='无权操作此设备')
    
    def toggle():
        device.is_alert_enabled = not device.is_alert_enabled
        return device.is_alert_enabled
    
    result = execute_db_operation(db, toggle, commit=True)
    
    if not result.success:
        logger.error(f"Failed to toggle alert for device {device_id}: {result.error}")
        raise BadRequestException(message=f'操作失败: {str(result.error)}')
    
    logger.info(f"Alert toggled for device {device_id}: is_alert_enabled={result.data}")
    
    return ApiResponseBuilder.success(
        data={
            'device_id': device_id,
            'is_alert_enabled': result.data
        },
        message='预警状态已更新'
    ).to_json(), 200
