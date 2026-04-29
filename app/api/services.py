from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
import uuid

from app import db
from app.models import ServiceType, ServiceOrder, User, Elderly, Volunteer, VolunteerGroup, Grid
from app.utils.geo import calculate_distance
from config import Config

services = Blueprint('services', __name__)


@services.route('/types', methods=['GET'])
def get_service_types():
    category = request.args.get('category')
    
    query = ServiceType.query.filter_by(is_active=True)
    
    if category:
        query = query.filter_by(service_category=category)
    
    service_types = query.all()
    
    result = {
        'public': [],
        'value_added': []
    }
    
    for st in service_types:
        service_data = {
            'id': st.id,
            'service_code': st.service_code,
            'name': st.name,
            'description': st.description,
            'service_category': st.service_category,
            'price': st.price,
            'estimated_duration': st.estimated_duration
        }
        
        if st.service_category == 'public':
            result['public'].append(service_data)
        else:
            result['value_added'].append(service_data)
    
    if category == 'public':
        return jsonify({'services': result['public']}), 200
    elif category == 'value_added':
        return jsonify({'services': result['value_added']}), 200
    
    return jsonify(result), 200


@services.route('/types', methods=['POST'])
@jwt_required()
def create_service_type():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    data = request.get_json()
    
    if not data or 'service_code' not in data or 'name' not in data or 'service_category' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if ServiceType.query.filter_by(service_code=data['service_code']).first():
        return jsonify({'message': '服务代码已存在'}), 400
    
    service_type = ServiceType(
        service_code=data['service_code'],
        name=data['name'],
        description=data.get('description'),
        service_category=data['service_category'],
        price=data.get('price'),
        estimated_duration=data.get('estimated_duration'),
        is_active=True
    )
    
    db.session.add(service_type)
    
    try:
        db.session.commit()
        return jsonify({
            'message': '服务类型创建成功',
            'service_type': {
                'id': service_type.id,
                'service_code': service_type.service_code,
                'name': service_type.name
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '创建失败', 'error': str(e)}), 500


@services.route('/types/<int:service_type_id>', methods=['PUT'])
@jwt_required()
def update_service_type(service_type_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    service_type = ServiceType.query.get_or_404(service_type_id)
    data = request.get_json()
    
    if 'name' in data:
        service_type.name = data['name']
    if 'description' in data:
        service_type.description = data['description']
    if 'price' in data:
        service_type.price = data['price']
    if 'estimated_duration' in data:
        service_type.estimated_duration = data['estimated_duration']
    if 'is_active' in data:
        service_type.is_active = data['is_active']
    
    try:
        db.session.commit()
        return jsonify({'message': '服务类型更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@services.route('/public', methods=['GET'])
@jwt_required()
def get_public_services():
    public_services = ServiceType.query.filter_by(
        service_category='public', 
        is_active=True
    ).all()
    
    result = []
    for service in public_services:
        result.append({
            'id': service.id,
            'service_code': service.service_code,
            'name': service.name,
            'description': service.description,
            'service_category': 'public',
            'price': 0.0,
            'estimated_duration': service.estimated_duration,
            'is_free': True
        })
    
    return jsonify({
        'public_services': result,
        'count': len(result),
        'note': '公益服务面向高龄、独居等困难老人免费提供'
    }), 200


@services.route('/value-added', methods=['GET'])
@jwt_required()
def get_value_added_services():
    value_added_services = ServiceType.query.filter_by(
        service_category='value_added', 
        is_active=True
    ).all()
    
    result = []
    for service in value_added_services:
        result.append({
            'id': service.id,
            'service_code': service.service_code,
            'name': service.name,
            'description': service.description,
            'service_category': 'value_added',
            'price': service.price,
            'estimated_duration': service.estimated_duration,
            'is_free': False
        })
    
    return jsonify({
        'value_added_services': result,
        'count': len(result),
        'note': '普惠服务价格亲民，实现平台自我造血与可持续运营'
    }), 200


@services.route('/check-eligibility', methods=['POST'])
@jwt_required()
def check_public_service_eligibility():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    data = request.get_json()
    
    if user.role == 'elderly':
        elderly = user.elderly_profile
    elif 'elderly_id' in data:
        elderly = Elderly.query.get(data['elderly_id'])
    else:
        return jsonify({'message': '请提供老人ID'}), 400
    
    if not elderly:
        return jsonify({'message': '老人不存在'}), 404
    
    eligibility_factors = {
        'is_senior_citizen': elderly.is_senior_citizen,
        'is_living_alone': elderly.is_living_alone,
        'has_difficulty': elderly.has_difficulty,
        'age': user.age
    }
    
    is_eligible = (
        elderly.is_senior_citizen or 
        elderly.is_living_alone or 
        elderly.has_difficulty or
        (user.age and user.age >= 70)
    )
    
    return jsonify({
        'user_id': user.id,
        'elderly_id': elderly.id,
        'is_eligible_for_public_services': is_eligible,
        'eligibility_factors': eligibility_factors,
        'note': '高龄、独居、生活困难老人可享受免费公益服务'
    }), 200


def _generate_order_code():
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    unique_id = uuid.uuid4().hex[:6].upper()
    return f'ORD-{timestamp}-{unique_id}'
