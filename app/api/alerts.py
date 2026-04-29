from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime

from app import db
from app.models import Alert, AlertRecipient, User, Elderly, SmartDevice
from app.services.alert_service import AlertService

alerts = Blueprint('alerts', __name__)


@alerts.route('', methods=['GET'])
@jwt_required()
def get_all_alerts():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status')
    alert_type = request.args.get('alert_type')
    alert_level = request.args.get('alert_level')
    elderly_id = request.args.get('elderly_id', type=int)
    
    query = Alert.query
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
        if elderly:
            query = query.filter_by(elderly_id=elderly.id)
    elif user.role == 'volunteer':
        query = query.join(AlertRecipient).filter(
            AlertRecipient.user_id == user.id
        )
    elif elderly_id and user.role == 'admin':
        query = query.filter_by(elderly_id=elderly_id)
    
    if status:
        query = query.filter_by(status=status)
    if alert_type:
        query = query.filter_by(alert_type=alert_type)
    if alert_level:
        query = query.filter_by(alert_level=alert_level)
    
    pagination = query.order_by(Alert.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    alerts_data = []
    for alert in pagination.items:
        elderly = alert.elderly
        device = alert.device
        
        alert_data = {
            'id': alert.id,
            'alert_code': alert.alert_code,
            'alert_type': alert.alert_type,
            'alert_type_name': AlertService.ALERT_TYPES.get(alert.alert_type, alert.alert_type),
            'alert_level': alert.alert_level,
            'alert_level_name': AlertService.ALERT_LEVELS.get(alert.alert_level, alert.alert_level),
            'description': alert.description,
            'latitude': alert.latitude,
            'longitude': alert.longitude,
            'status': alert.status,
            'acknowledged_at': alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            'resolved_at': alert.resolved_at.isoformat() if alert.resolved_at else None,
            'resolution_notes': alert.resolution_notes,
            'elderly': {
                'id': elderly.id,
                'user_id': elderly.user.id,
                'full_name': elderly.user.full_name,
                'phone': elderly.user.phone
            } if elderly else None,
            'device': {
                'id': device.id,
                'device_code': device.device_code,
                'device_type': device.device_type
            } if device else None,
            'created_at': alert.created_at.isoformat()
        }
        alerts_data.append(alert_data)
    
    return jsonify({
        'alerts': alerts_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@alerts.route('/<int:alert_id>', methods=['GET'])
@jwt_required()
def get_alert(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    
    elderly = alert.elderly
    device = alert.device
    triggered_by = alert.triggered_by
    acknowledged_by = alert.acknowledged_by
    
    alert_data = {
        'id': alert.id,
        'alert_code': alert.alert_code,
        'alert_type': alert.alert_type,
        'alert_type_name': AlertService.ALERT_TYPES.get(alert.alert_type, alert.alert_type),
        'alert_level': alert.alert_level,
        'alert_level_name': AlertService.ALERT_LEVELS.get(alert.alert_level, alert.alert_level),
        'description': alert.description,
        'latitude': alert.latitude,
        'longitude': alert.longitude,
        'status': alert.status,
        'acknowledged_at': alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        'resolved_at': alert.resolved_at.isoformat() if alert.resolved_at else None,
        'resolution_notes': alert.resolution_notes,
        'elderly': {
            'id': elderly.id,
            'user_id': elderly.user.id,
            'full_name': elderly.user.full_name,
            'phone': elderly.user.phone,
            'address': elderly.user.address,
            'emergency_contact_name': elderly.emergency_contact_name,
            'emergency_contact_phone': elderly.emergency_contact_phone
        } if elderly else None,
        'device': {
            'id': device.id,
            'device_code': device.device_code,
            'device_type': device.device_type,
            'name': device.name,
            'location': device.location
        } if device else None,
        'triggered_by': {
            'id': triggered_by.id,
            'full_name': triggered_by.full_name,
            'phone': triggered_by.phone
        } if triggered_by else None,
        'acknowledged_by': {
            'id': acknowledged_by.id,
            'full_name': acknowledged_by.full_name,
            'phone': acknowledged_by.phone
        } if acknowledged_by else None,
        'created_at': alert.created_at.isoformat()
    }
    
    recipients = AlertRecipient.query.filter_by(alert_id=alert.id).all()
    recipients_data = []
    for recipient in recipients:
        recipient_user = User.query.get(recipient.user_id)
        recipients_data.append({
            'id': recipient.id,
            'user_id': recipient.user_id,
            'full_name': recipient_user.full_name if recipient_user else None,
            'phone': recipient_user.phone if recipient_user else None,
            'recipient_type': recipient.recipient_type,
            'notification_sent': recipient.notification_sent,
            'notification_sent_at': recipient.notification_sent_at.isoformat() if recipient.notification_sent_at else None,
            'acknowledged': recipient.acknowledged,
            'acknowledged_at': recipient.acknowledged_at.isoformat() if recipient.acknowledged_at else None
        })
    alert_data['recipients'] = recipients_data
    
    return jsonify(alert_data), 200


@alerts.route('/create', methods=['POST'])
@jwt_required()
def create_manual_alert():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    data = request.get_json()
    
    if not data or 'elderly_id' not in data or 'alert_type' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    elderly = Elderly.query.get(data['elderly_id'])
    if not elderly:
        return jsonify({'message': '老人不存在'}), 404
    
    alert_service = AlertService(db)
    alert = alert_service.create_manual_alert(
        elderly_id=data['elderly_id'],
        alert_type=data['alert_type'],
        triggered_by_id=current_user_id,
        description=data.get('description'),
        latitude=data.get('latitude'),
        longitude=data.get('longitude')
    )
    
    if alert:
        return jsonify({
            'message': '预警创建成功',
            'alert': {
                'id': alert.id,
                'alert_code': alert.alert_code,
                'status': alert.status
            }
        }), 201
    else:
        return jsonify({'message': '预警创建失败'}), 500


@alerts.route('/<int:alert_id>/acknowledge', methods=['POST'])
@jwt_required()
def acknowledge_alert(alert_id):
    current_user_id = get_jwt_identity()
    
    alert_service = AlertService(db)
    alert = alert_service.acknowledge_alert(alert_id, current_user_id)
    
    if alert:
        return jsonify({
            'message': '预警已确认',
            'alert': {
                'id': alert.id,
                'status': alert.status,
                'acknowledged_at': alert.acknowledged_at.isoformat() if alert.acknowledged_at else None
            }
        }), 200
    else:
        return jsonify({'message': '预警不存在'}), 404


@alerts.route('/<int:alert_id>/resolve', methods=['POST'])
@jwt_required()
def resolve_alert(alert_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    data = request.get_json() or {}
    
    alert_service = AlertService(db)
    alert = alert_service.resolve_alert(
        alert_id, 
        current_user_id, 
        data.get('resolution_notes')
    )
    
    if alert:
        return jsonify({
            'message': '预警已处理',
            'alert': {
                'id': alert.id,
                'status': alert.status,
                'resolved_at': alert.resolved_at.isoformat() if alert.resolved_at else None
            }
        }), 200
    else:
        return jsonify({'message': '预警不存在'}), 404


@alerts.route('/statistics', methods=['GET'])
@jwt_required()
def get_alert_statistics():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    elderly_id = request.args.get('elderly_id', type=int)
    
    if user.role == 'elderly' and not elderly_id:
        elderly = user.elderly_profile
        if elderly:
            elderly_id = elderly.id
    
    alert_service = AlertService(db)
    stats = alert_service.get_alert_statistics(elderly_id)
    
    stats['alert_types_info'] = AlertService.ALERT_TYPES
    stats['alert_levels_info'] = AlertService.ALERT_LEVELS
    
    return jsonify(stats), 200


@alerts.route('/my-pending', methods=['GET'])
@jwt_required()
def get_my_pending_alerts():
    current_user_id = get_jwt_identity()
    
    pending_alerts = Alert.query.join(AlertRecipient).filter(
        AlertRecipient.user_id == current_user_id,
        Alert.status == 'pending'
    ).order_by(Alert.created_at.desc()).all()
    
    alerts_data = []
    for alert in pending_alerts:
        elderly = alert.elderly
        alerts_data.append({
            'id': alert.id,
            'alert_code': alert.alert_code,
            'alert_type': alert.alert_type,
            'alert_type_name': AlertService.ALERT_TYPES.get(alert.alert_type, alert.alert_type),
            'alert_level': alert.alert_level,
            'alert_level_name': AlertService.ALERT_LEVELS.get(alert.alert_level, alert.alert_level),
            'description': alert.description,
            'latitude': alert.latitude,
            'longitude': alert.longitude,
            'elderly': {
                'full_name': elderly.user.full_name if elderly and elderly.user else None,
                'phone': elderly.user.phone if elderly and elderly.user else None,
                'address': elderly.user.address if elderly and elderly.user else None
            } if elderly else None,
            'created_at': alert.created_at.isoformat()
        })
    
    return jsonify({
        'pending_alerts': alerts_data,
        'count': len(alerts_data)
    }), 200
