from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime

from app import db
from app.models import SmartDevice, DeviceData, Elderly, User, Alert
from app.utils.geo import calculate_distance
from app.services.alert_service import AlertService

devices = Blueprint('devices', __name__)


@devices.route('', methods=['GET'])
@jwt_required()
def get_all_devices():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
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
    
    return jsonify({
        'devices': devices_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@devices.route('/<int:device_id>', methods=['GET'])
@jwt_required()
def get_device(device_id):
    device = SmartDevice.query.get_or_404(device_id)
    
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
    
    return jsonify(device_data), 200


@devices.route('', methods=['POST'])
@jwt_required()
def register_device():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    data = request.get_json()
    
    if not data or 'device_code' not in data or 'device_type' not in data or 'elderly_id' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if SmartDevice.query.filter_by(device_code=data['device_code']).first():
        return jsonify({'message': '设备代码已存在'}), 400
    
    elderly = Elderly.query.get(data['elderly_id'])
    if not elderly:
        return jsonify({'message': '老人不存在'}), 404
    
    device = SmartDevice(
        device_code=data['device_code'],
        device_type=data['device_type'],
        elderly_id=data['elderly_id'],
        name=data.get('name'),
        location=data.get('location'),
        is_alert_enabled=data.get('is_alert_enabled', True)
    )
    
    db.session.add(device)
    
    try:
        db.session.commit()
        return jsonify({
            'message': '设备注册成功',
            'device': {
                'id': device.id,
                'device_code': device.device_code,
                'device_type': device.device_type
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '注册失败', 'error': str(e)}), 500


@devices.route('/<int:device_id>', methods=['PUT'])
@jwt_required()
def update_device(device_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    device = SmartDevice.query.get_or_404(device_id)
    data = request.get_json()
    
    if 'name' in data:
        device.name = data['name']
    if 'location' in data:
        device.location = data['location']
    if 'status' in data:
        device.status = data['status']
    if 'is_alert_enabled' in data:
        device.is_alert_enabled = data['is_alert_enabled']
    
    try:
        db.session.commit()
        return jsonify({'message': '设备更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@devices.route('/report', methods=['POST'])
def report_device_data():
    data = request.get_json()
    
    if not data or 'device_code' not in data:
        return jsonify({'message': '缺少设备代码'}), 400
    
    device = SmartDevice.query.filter_by(device_code=data['device_code']).first()
    if not device:
        return jsonify({'message': '设备不存在'}), 404
    
    device.last_heartbeat = datetime.utcnow()
    if 'battery_level' in data:
        device.battery_level = data['battery_level']
    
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
    
    try:
        db.session.commit()
        
        if data.get('is_alert') and device.is_alert_enabled:
            alert_service = AlertService(db)
            alert = alert_service.create_alert_from_device(device, device_data)
            return jsonify({
                'message': '数据上报成功，已触发预警',
                'alert_id': alert.id if alert else None
            }), 200
        
        return jsonify({'message': '数据上报成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '上报失败', 'error': str(e)}), 500


@devices.route('/<int:device_id>/data', methods=['GET'])
@jwt_required()
def get_device_data(device_id):
    device = SmartDevice.query.get_or_404(device_id)
    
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
    
    return jsonify({
        'device_code': device.device_code,
        'data': data_list,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@devices.route('/<int:device_id>/toggle-alert', methods=['POST'])
@jwt_required()
def toggle_device_alert(device_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer', 'elderly']:
        return jsonify({'message': '权限不足'}), 403
    
    device = SmartDevice.query.get_or_404(device_id)
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
        if elderly and device.elderly_id != elderly.id:
            return jsonify({'message': '无权操作此设备'}), 403
    
    device.is_alert_enabled = not device.is_alert_enabled
    
    try:
        db.session.commit()
        return jsonify({
            'message': '预警状态已更新',
            'is_alert_enabled': device.is_alert_enabled
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500
