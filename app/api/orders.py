from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
import uuid

from app import db
from app.models import (
    ServiceOrder, ServiceType, User, Elderly, 
    Volunteer, VolunteerGroup, Grid
)
from app.utils.geo import calculate_distance, find_closest_entity

orders = Blueprint('orders', __name__)


def _generate_order_code():
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    unique_id = uuid.uuid4().hex[:6].upper()
    return f'ORD-{timestamp}-{unique_id}'


def _find_closest_volunteer(elderly_lat, elderly_lon, service_type_id=None):
    all_volunteers = Volunteer.query.join(User).all()
    
    def get_volunteer_coords(volunteer):
        return volunteer.user.latitude, volunteer.user.longitude
    
    available_volunteers = []
    for volunteer in all_volunteers:
        if volunteer.user.latitude and volunteer.user.longitude:
            available_volunteers.append(volunteer)
    
    if not available_volunteers:
        return None
    
    closest_volunteer, min_distance = find_closest_entity(
        elderly_lat, elderly_lon,
        available_volunteers,
        get_volunteer_coords
    )
    
    return closest_volunteer


@orders.route('', methods=['GET'])
@jwt_required()
def get_orders():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status')
    service_category = request.args.get('service_category')
    elderly_id = request.args.get('elderly_id', type=int)
    volunteer_id = request.args.get('volunteer_id', type=int)
    
    query = ServiceOrder.query
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
        if elderly:
            query = query.filter_by(elderly_id=user.id)
    elif user.role == 'volunteer':
        query = query.filter_by(volunteer_id=user.id)
    elif user.role == 'admin':
        if elderly_id:
            query = query.filter_by(elderly_id=elderly_id)
        if volunteer_id:
            query = query.filter_by(volunteer_id=volunteer_id)
    
    if status:
        query = query.filter_by(status=status)
    
    if service_category:
        query = query.join(ServiceType).filter(
            ServiceType.service_category == service_category
        )
    
    pagination = query.order_by(ServiceOrder.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    orders_data = []
    for order in pagination.items:
        service_type = order.service_type
        elderly_user = order.elderly_user
        volunteer_user = order.volunteer_user
        
        order_data = {
            'id': order.id,
            'order_code': order.order_code,
            'status': order.status,
            'scheduled_time': order.scheduled_time.isoformat() if order.scheduled_time else None,
            'actual_start_time': order.actual_start_time.isoformat() if order.actual_start_time else None,
            'actual_end_time': order.actual_end_time.isoformat() if order.actual_end_time else None,
            'address': order.address,
            'latitude': order.latitude,
            'longitude': order.longitude,
            'requirements': order.requirements,
            'notes': order.notes,
            'price': order.price,
            'payment_status': order.payment_status,
            'rating': order.rating,
            'feedback': order.feedback,
            'service_type': {
                'id': service_type.id,
                'service_code': service_type.service_code,
                'name': service_type.name,
                'service_category': service_type.service_category,
                'price': service_type.price
            } if service_type else None,
            'elderly_user': {
                'id': elderly_user.id,
                'full_name': elderly_user.full_name,
                'phone': elderly_user.phone,
                'address': elderly_user.address
            } if elderly_user else None,
            'volunteer_user': {
                'id': volunteer_user.id,
                'full_name': volunteer_user.full_name,
                'phone': volunteer_user.phone
            } if volunteer_user else None,
            'created_at': order.created_at.isoformat()
        }
        orders_data.append(order_data)
    
    return jsonify({
        'orders': orders_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@orders.route('/<int:order_id>', methods=['GET'])
@jwt_required()
def get_order(order_id):
    order = ServiceOrder.query.get_or_404(order_id)
    
    service_type = order.service_type
    elderly_user = order.elderly_user
    volunteer_user = order.volunteer_user
    
    order_data = {
        'id': order.id,
        'order_code': order.order_code,
        'status': order.status,
        'scheduled_time': order.scheduled_time.isoformat() if order.scheduled_time else None,
        'actual_start_time': order.actual_start_time.isoformat() if order.actual_start_time else None,
        'actual_end_time': order.actual_end_time.isoformat() if order.actual_end_time else None,
        'address': order.address,
        'latitude': order.latitude,
        'longitude': order.longitude,
        'requirements': order.requirements,
        'notes': order.notes,
        'price': order.price,
        'payment_status': order.payment_status,
        'rating': order.rating,
        'feedback': order.feedback,
        'service_type': {
            'id': service_type.id,
            'service_code': service_type.service_code,
            'name': service_type.name,
            'description': service_type.description,
            'service_category': service_type.service_category,
            'price': service_type.price,
            'estimated_duration': service_type.estimated_duration
        } if service_type else None,
        'elderly_user': {
            'id': elderly_user.id,
            'full_name': elderly_user.full_name,
            'phone': elderly_user.phone,
            'email': elderly_user.email,
            'address': elderly_user.address,
            'gender': elderly_user.gender,
            'age': elderly_user.age
        } if elderly_user else None,
        'volunteer_user': {
            'id': volunteer_user.id,
            'full_name': volunteer_user.full_name,
            'phone': volunteer_user.phone,
            'email': volunteer_user.email
        } if volunteer_user else None,
        'created_at': order.created_at.isoformat()
    }
    
    return jsonify(order_data), 200


@orders.route('/create', methods=['POST'])
@jwt_required()
def create_order():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    data = request.get_json()
    
    if not data or 'service_type_id' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    service_type = ServiceType.query.get(data['service_type_id'])
    if not service_type:
        return jsonify({'message': '服务类型不存在'}), 404
    
    elderly_id = data.get('elderly_id', user.id if user.role == 'elderly' else None)
    if not elderly_id:
        return jsonify({'message': '请指定服务对象'}), 400
    
    elderly_user = User.query.get(elderly_id)
    if not elderly_user:
        return jsonify({'message': '用户不存在'}), 404
    
    if service_type.service_category == 'public':
        elderly_profile = elderly_user.elderly_profile
        if not elderly_profile:
            return jsonify({'message': '该用户不是老人，无法预约公益服务'}), 400
        
        is_eligible = (
            elderly_profile.is_senior_citizen or 
            elderly_profile.is_living_alone or 
            elderly_profile.has_difficulty or
            (elderly_user.age and elderly_user.age >= 70)
        )
        
        if not is_eligible:
            return jsonify({
                'message': '该用户不符合公益服务资格，公益服务仅面向高龄、独居、生活困难老人',
                'eligibility_check': {
                    'is_senior_citizen': elderly_profile.is_senior_citizen,
                    'is_living_alone': elderly_profile.is_living_alone,
                    'has_difficulty': elderly_profile.has_difficulty,
                    'age': elderly_user.age
                }
            }), 400
    
    scheduled_time = None
    if 'scheduled_time' in data:
        try:
            scheduled_time = datetime.fromisoformat(data['scheduled_time'].replace('Z', '+00:00'))
        except ValueError:
            pass
    
    order = ServiceOrder(
        order_code=_generate_order_code(),
        elderly_id=elderly_id,
        service_type_id=data['service_type_id'],
        status='pending',
        scheduled_time=scheduled_time,
        address=data.get('address', elderly_user.address),
        latitude=data.get('latitude', elderly_user.latitude),
        longitude=data.get('longitude', elderly_user.longitude),
        requirements=data.get('requirements'),
        price=0.0 if service_type.service_category == 'public' else service_type.price,
        payment_status='paid' if service_type.service_category == 'public' else 'unpaid'
    )
    
    if elderly_user.latitude and elderly_user.longitude:
        closest_volunteer = _find_closest_volunteer(
            elderly_user.latitude,
            elderly_user.longitude,
            data['service_type_id']
        )
        if closest_volunteer:
            order.volunteer_id = closest_volunteer.user.id
            order.status = 'assigned'
    
    db.session.add(order)
    
    try:
        db.session.commit()
        
        return jsonify({
            'message': '订单创建成功',
            'order': {
                'id': order.id,
                'order_code': order.order_code,
                'status': order.status,
                'service_category': service_type.service_category,
                'price': order.price,
                'is_free': service_type.service_category == 'public'
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '创建失败', 'error': str(e)}), 500


@orders.route('/<int:order_id>/accept', methods=['POST'])
@jwt_required()
def accept_order(order_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['volunteer', 'admin']:
        return jsonify({'message': '权限不足'}), 403
    
    order = ServiceOrder.query.get_or_404(order_id)
    
    if order.status not in ['pending', 'assigned']:
        return jsonify({'message': '订单状态不允许接受'}), 400
    
    if user.role == 'volunteer':
        order.volunteer_id = user.id
    
    order.status = 'accepted'
    order.actual_start_time = datetime.utcnow()
    
    try:
        db.session.commit()
        return jsonify({
            'message': '订单已接受',
            'order': {
                'id': order.id,
                'status': order.status,
                'actual_start_time': order.actual_start_time.isoformat() if order.actual_start_time else None
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@orders.route('/<int:order_id>/complete', methods=['POST'])
@jwt_required()
def complete_order(order_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['volunteer', 'admin']:
        return jsonify({'message': '权限不足'}), 403
    
    order = ServiceOrder.query.get_or_404(order_id)
    
    if order.status != 'accepted':
        return jsonify({'message': '订单状态不允许完成'}), 400
    
    order.status = 'completed'
    order.actual_end_time = datetime.utcnow()
    
    if user.role == 'volunteer' and user.volunteer_profile:
        user.volunteer_profile.completed_services += 1
    
    try:
        db.session.commit()
        return jsonify({
            'message': '订单已完成',
            'order': {
                'id': order.id,
                'status': order.status,
                'actual_end_time': order.actual_end_time.isoformat() if order.actual_end_time else None
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@orders.route('/<int:order_id>/rate', methods=['POST'])
@jwt_required()
def rate_order(order_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    order = ServiceOrder.query.get_or_404(order_id)
    
    if order.elderly_id != user.id and user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    if order.status != 'completed':
        return jsonify({'message': '订单未完成，无法评价'}), 400
    
    data = request.get_json()
    
    if not data or 'rating' not in data:
        return jsonify({'message': '请提供评分'}), 400
    
    rating = data['rating']
    if not (1 <= rating <= 5):
        return jsonify({'message': '评分必须在1-5之间'}), 400
    
    order.rating = rating
    order.feedback = data.get('feedback')
    
    if order.volunteer_id and order.volunteer_user and order.volunteer_user.volunteer_profile:
        volunteer = order.volunteer_user.volunteer_profile
        if volunteer.rating is None:
            volunteer.rating = rating
        else:
            volunteer.rating = (volunteer.rating * volunteer.completed_services + rating) / (volunteer.completed_services + 1)
    
    try:
        db.session.commit()
        return jsonify({'message': '评价提交成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@orders.route('/<int:order_id>/cancel', methods=['POST'])
@jwt_required()
def cancel_order(order_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    order = ServiceOrder.query.get_or_404(order_id)
    
    if order.elderly_id != user.id and user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    if order.status in ['completed', 'cancelled']:
        return jsonify({'message': '订单状态不允许取消'}), 400
    
    order.status = 'cancelled'
    
    try:
        db.session.commit()
        return jsonify({
            'message': '订单已取消',
            'order': {
                'id': order.id,
                'status': order.status
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@orders.route('/statistics', methods=['GET'])
@jwt_required()
def get_order_statistics():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    from sqlalchemy import func, case
    
    query = ServiceOrder.query
    
    if user.role == 'elderly':
        query = query.filter_by(elderly_id=user.id)
    elif user.role == 'volunteer':
        query = query.filter_by(volunteer_id=user.id)
    
    stats = {
        'total': query.count(),
        'by_status': {},
        'by_category': {},
        'total_revenue': 0.0,
        'public_services_count': 0,
        'value_added_services_count': 0
    }
    
    status_stats = query.with_entities(
        ServiceOrder.status, func.count(ServiceOrder.id)
    ).group_by(ServiceOrder.status).all()
    
    for status, count in status_stats:
        stats['by_status'][status] = count
    
    category_stats = query.join(ServiceType).with_entities(
        ServiceType.service_category, 
        func.count(ServiceOrder.id),
        func.sum(ServiceOrder.price)
    ).group_by(ServiceType.service_category).all()
    
    for category, count, revenue in category_stats:
        stats['by_category'][category] = {
            'count': count,
            'total_revenue': float(revenue) if revenue else 0.0
        }
        
        if category == 'public':
            stats['public_services_count'] = count
        else:
            stats['value_added_services_count'] = count
            if revenue:
                stats['total_revenue'] += float(revenue)
    
    return jsonify(stats), 200
