from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity

from app import db
from app.models import User, Elderly, Volunteer, Grid, VolunteerGroup
from app.utils.geo import calculate_distance

users = Blueprint('users', __name__)


@users.route('', methods=['GET'])
@jwt_required()
def get_all_users():
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    role = request.args.get('role')
    search = request.args.get('search')
    
    query = User.query
    
    if role:
        query = query.filter_by(role=role)
    
    if search:
        search_pattern = f'%{search}%'
        query = query.filter(
            (User.username.like(search_pattern)) |
            (User.full_name.like(search_pattern)) |
            (User.phone.like(search_pattern))
        )
    
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    
    users_data = []
    for user in pagination.items:
        user_data = {
            'id': user.id,
            'username': user.username,
            'phone': user.phone,
            'email': user.email,
            'full_name': user.full_name,
            'role': user.role,
            'gender': user.gender,
            'age': user.age,
            'address': user.address,
            'latitude': user.latitude,
            'longitude': user.longitude,
            'is_active': user.is_active,
            'created_at': user.created_at.isoformat()
        }
        
        if user.role == 'elderly' and user.elderly_profile:
            user_data['elderly_info'] = {
                'is_senior_citizen': user.elderly_profile.is_senior_citizen,
                'is_living_alone': user.elderly_profile.is_living_alone,
                'has_difficulty': user.elderly_profile.has_difficulty,
                'grid_id': user.elderly_profile.grid_id
            }
        
        if user.role == 'volunteer' and user.volunteer_profile:
            user_data['volunteer_info'] = {
                'is_leader': user.volunteer_profile.is_leader,
                'rating': user.volunteer_profile.rating,
                'completed_services': user.volunteer_profile.completed_services,
                'group_id': user.volunteer_profile.group_id
            }
        
        users_data.append(user_data)
    
    return jsonify({
        'users': users_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@users.route('/<int:user_id>', methods=['GET'])
@jwt_required()
def get_user(user_id):
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin' and str(current_user_id) != str(user_id):
        return jsonify({'message': '权限不足'}), 403
    
    user = User.query.get_or_404(user_id)
    
    user_data = {
        'id': user.id,
        'username': user.username,
        'phone': user.phone,
        'email': user.email,
        'full_name': user.full_name,
        'role': user.role,
        'gender': user.gender,
        'age': user.age,
        'address': user.address,
        'latitude': user.latitude,
        'longitude': user.longitude,
        'is_active': user.is_active,
        'created_at': user.created_at.isoformat()
    }
    
    if user.role == 'elderly' and user.elderly_profile:
        elderly = user.elderly_profile
        user_data['elderly_info'] = {
            'is_senior_citizen': elderly.is_senior_citizen,
            'is_living_alone': elderly.is_living_alone,
            'has_difficulty': elderly.has_difficulty,
            'difficulty_description': elderly.difficulty_description,
            'emergency_contact_name': elderly.emergency_contact_name,
            'emergency_contact_phone': elderly.emergency_contact_phone,
            'medical_conditions': elderly.medical_conditions,
            'grid_id': elderly.grid_id
        }
    
    if user.role == 'volunteer' and user.volunteer_profile:
        volunteer = user.volunteer_profile
        user_data['volunteer_info'] = {
            'is_leader': volunteer.is_leader,
            'skills': volunteer.skills,
            'availability': volunteer.availability,
            'rating': volunteer.rating,
            'completed_services': volunteer.completed_services,
            'group_id': volunteer.group_id
        }
    
    return jsonify(user_data), 200


@users.route('/<int:user_id>', methods=['PUT'])
@jwt_required()
def update_user(user_id):
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin' and str(current_user_id) != str(user_id):
        return jsonify({'message': '权限不足'}), 403
    
    user = User.query.get_or_404(user_id)
    data = request.get_json()
    
    if 'full_name' in data:
        user.full_name = data['full_name']
    if 'gender' in data:
        user.gender = data['gender']
    if 'age' in data:
        user.age = data['age']
    if 'address' in data:
        user.address = data['address']
    if 'latitude' in data:
        user.latitude = data['latitude']
    if 'longitude' in data:
        user.longitude = data['longitude']
    if 'email' in data:
        if User.query.filter_by(email=data['email']).first() and User.query.filter_by(email=data['email']).first().id != user.id:
            return jsonify({'message': '邮箱已被使用'}), 400
        user.email = data['email']
    
    if current_user.role == 'admin':
        if 'role' in data:
            if data['role'] in ['user', 'elderly', 'volunteer', 'admin']:
                user.role = data['role']
        if 'is_active' in data:
            user.is_active = data['is_active']
    
    try:
        db.session.commit()
        
        if user.role == 'elderly' and user.elderly_profile:
            elderly = user.elderly_profile
            if 'is_living_alone' in data:
                elderly.is_living_alone = data['is_living_alone']
            if 'has_difficulty' in data:
                elderly.has_difficulty = data['has_difficulty']
            if 'difficulty_description' in data:
                elderly.difficulty_description = data['difficulty_description']
            if 'emergency_contact_name' in data:
                elderly.emergency_contact_name = data['emergency_contact_name']
            if 'emergency_contact_phone' in data:
                elderly.emergency_contact_phone = data['emergency_contact_phone']
            if 'medical_conditions' in data:
                elderly.medical_conditions = data['medical_conditions']
            if 'grid_id' in data:
                elderly.grid_id = data['grid_id']
            db.session.commit()
        
        if user.role == 'volunteer' and user.volunteer_profile:
            volunteer = user.volunteer_profile
            if 'skills' in data:
                volunteer.skills = data['skills']
            if 'availability' in data:
                volunteer.availability = data['availability']
            if 'is_leader' in data:
                volunteer.is_leader = data['is_leader']
            if 'group_id' in data:
                volunteer.group_id = data['group_id']
            db.session.commit()
        
        return jsonify({'message': '用户信息更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@users.route('/<int:user_id>/deactivate', methods=['POST'])
@jwt_required()
def deactivate_user(user_id):
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    user = User.query.get_or_404(user_id)
    user.is_active = False
    
    try:
        db.session.commit()
        return jsonify({'message': '用户已停用'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@users.route('/<int:user_id>/activate', methods=['POST'])
@jwt_required()
def activate_user(user_id):
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    user = User.query.get_or_404(user_id)
    user.is_active = True
    
    try:
        db.session.commit()
        return jsonify({'message': '用户已激活'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@users.route('/nearby-volunteers', methods=['POST'])
@jwt_required()
def find_nearby_volunteers():
    data = request.get_json()
    
    if not data or 'latitude' not in data or 'longitude' not in data:
        return jsonify({'message': '缺少坐标参数'}), 400
    
    target_lat = data['latitude']
    target_lon = data['longitude']
    radius_km = data.get('radius_km', 5.0)
    
    all_volunteers = Volunteer.query.join(User).all()
    
    nearby_volunteers = []
    for volunteer in all_volunteers:
        user = volunteer.user
        if user.latitude and user.longitude:
            distance = calculate_distance(
                target_lat, target_lon,
                user.latitude, user.longitude
            )
            
            if distance <= radius_km:
                volunteer_data = {
                    'id': volunteer.id,
                    'user_id': user.id,
                    'full_name': user.full_name,
                    'phone': user.phone,
                    'address': user.address,
                    'latitude': user.latitude,
                    'longitude': user.longitude,
                    'distance_km': round(distance, 2),
                    'is_leader': volunteer.is_leader,
                    'rating': volunteer.rating,
                    'completed_services': volunteer.completed_services,
                    'skills': volunteer.skills,
                    'availability': volunteer.availability,
                    'group_id': volunteer.group_id
                }
                nearby_volunteers.append(volunteer_data)
    
    nearby_volunteers.sort(key=lambda x: x['distance_km'])
    
    return jsonify({
        'nearby_volunteers': nearby_volunteers,
        'count': len(nearby_volunteers),
        'search_radius_km': radius_km
    }), 200


@users.route('/statistics', methods=['GET'])
@jwt_required()
def get_user_statistics():
    current_user_id = get_jwt_identity()
    current_user = User.query.get(current_user_id)
    
    if current_user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    from sqlalchemy import func
    
    stats = {
        'total_users': User.query.count(),
        'by_role': {},
        'active_users': User.query.filter_by(is_active=True).count(),
        'inactive_users': User.query.filter_by(is_active=False).count()
    }
    
    role_stats = User.query.with_entities(
        User.role, func.count(User.id)
    ).group_by(User.role).all()
    
    for role, count in role_stats:
        stats['by_role'][role] = count
    
    stats['elderly_with_difficulty'] = Elderly.query.filter_by(
        has_difficulty=True
    ).count()
    
    stats['elderly_living_alone'] = Elderly.query.filter_by(
        is_living_alone=True
    ).count()
    
    stats['volunteer_leaders'] = Volunteer.query.filter_by(
        is_leader=True
    ).count()
    
    return jsonify(stats), 200
