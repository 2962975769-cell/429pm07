from flask import Blueprint, request, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity

from app import db, bcrypt
from app.models import User, Elderly, Volunteer

auth = Blueprint('auth', __name__)


@auth.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    
    if not data or 'username' not in data or 'password' not in data or 'phone' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if User.query.filter_by(username=data['username']).first():
        return jsonify({'message': '用户名已存在'}), 400
    
    if User.query.filter_by(phone=data['phone']).first():
        return jsonify({'message': '手机号已注册'}), 400
    
    role = data.get('role', 'user')
    if role not in ['user', 'elderly', 'volunteer', 'admin']:
        role = 'user'
    
    user = User(
        username=data['username'],
        phone=data['phone'],
        email=data.get('email'),
        role=role,
        full_name=data.get('full_name', ''),
        gender=data.get('gender'),
        age=data.get('age'),
        address=data.get('address'),
        latitude=data.get('latitude'),
        longitude=data.get('longitude')
    )
    
    user.set_password(data['password'])
    
    db.session.add(user)
    
    try:
        db.session.commit()
        
        if role == 'elderly':
            elderly = Elderly(
                user_id=user.id,
                is_senior_citizen=data.get('is_senior_citizen', True),
                is_living_alone=data.get('is_living_alone', False),
                has_difficulty=data.get('has_difficulty', False),
                difficulty_description=data.get('difficulty_description'),
                emergency_contact_name=data.get('emergency_contact_name'),
                emergency_contact_phone=data.get('emergency_contact_phone'),
                emergency_contact_relation=data.get('emergency_contact_relation'),
                medical_conditions=data.get('medical_conditions'),
                medications=data.get('medications')
            )
            db.session.add(elderly)
            db.session.commit()
        
        elif role == 'volunteer':
            volunteer = Volunteer(
                user_id=user.id,
                is_leader=data.get('is_leader', False),
                skills=data.get('skills'),
                availability=data.get('availability')
            )
            db.session.add(volunteer)
            db.session.commit()
        
        return jsonify({
            'message': '注册成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'phone': user.phone,
                'full_name': user.full_name,
                'role': user.role
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '注册失败', 'error': str(e)}), 500


@auth.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    
    if not data or ('username' not in data and 'phone' not in data) or 'password' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if 'username' in data:
        user = User.query.filter_by(username=data['username']).first()
    else:
        user = User.query.filter_by(phone=data['phone']).first()
    
    if not user or not user.check_password(data['password']):
        return jsonify({'message': '用户名或密码错误'}), 401
    
    if not user.is_active:
        return jsonify({'message': '账户已被禁用'}), 403
    
    login_user(user)
    access_token = create_access_token(identity=user.id)
    
    user_data = {
        'id': user.id,
        'username': user.username,
        'phone': user.phone,
        'email': user.email,
        'full_name': user.full_name,
        'role': user.role,
        'address': user.address,
        'latitude': user.latitude,
        'longitude': user.longitude
    }
    
    if user.role == 'elderly' and user.elderly_profile:
        user_data['elderly_info'] = {
            'is_living_alone': user.elderly_profile.is_living_alone,
            'has_difficulty': user.elderly_profile.has_difficulty,
            'grid_id': user.elderly_profile.grid_id
        }
    
    if user.role == 'volunteer' and user.volunteer_profile:
        user_data['volunteer_info'] = {
            'is_leader': user.volunteer_profile.is_leader,
            'rating': user.volunteer_profile.rating,
            'group_id': user.volunteer_profile.group_id
        }
    
    return jsonify({
        'message': '登录成功',
        'access_token': access_token,
        'user': user_data
    }), 200


@auth.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'message': '登出成功'}), 200


@auth.route('/profile', methods=['GET'])
@login_required
@jwt_required()
def get_profile():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user:
        return jsonify({'message': '用户不存在'}), 404
    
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
        'created_at': user.created_at.isoformat()
    }
    
    if user.role == 'elderly' and user.elderly_profile:
        user_data['elderly_info'] = {
            'is_senior_citizen': user.elderly_profile.is_senior_citizen,
            'is_living_alone': user.elderly_profile.is_living_alone,
            'has_difficulty': user.elderly_profile.has_difficulty,
            'difficulty_description': user.elderly_profile.difficulty_description,
            'emergency_contact_name': user.elderly_profile.emergency_contact_name,
            'emergency_contact_phone': user.elderly_profile.emergency_contact_phone,
            'medical_conditions': user.elderly_profile.medical_conditions,
            'grid_id': user.elderly_profile.grid_id
        }
    
    if user.role == 'volunteer' and user.volunteer_profile:
        user_data['volunteer_info'] = {
            'is_leader': user.volunteer_profile.is_leader,
            'skills': user.volunteer_profile.skills,
            'availability': user.volunteer_profile.availability,
            'rating': user.volunteer_profile.rating,
            'completed_services': user.volunteer_profile.completed_services,
            'group_id': user.volunteer_profile.group_id
        }
    
    return jsonify(user_data), 200


@auth.route('/profile', methods=['PUT'])
@login_required
@jwt_required()
def update_profile():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if not user:
        return jsonify({'message': '用户不存在'}), 404
    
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
    
    if 'password' in data and 'old_password' in data:
        if not user.check_password(data['old_password']):
            return jsonify({'message': '原密码错误'}), 400
        user.set_password(data['password'])
    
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
            db.session.commit()
        
        if user.role == 'volunteer' and user.volunteer_profile:
            volunteer = user.volunteer_profile
            if 'skills' in data:
                volunteer.skills = data['skills']
            if 'availability' in data:
                volunteer.availability = data['availability']
            db.session.commit()
        
        return jsonify({'message': '更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@auth.route('/check-username', methods=['POST'])
def check_username():
    data = request.get_json()
    
    if not data or 'username' not in data:
        return jsonify({'message': '缺少用户名'}), 400
    
    user = User.query.filter_by(username=data['username']).first()
    
    return jsonify({
        'available': user is None
    }), 200


@auth.route('/check-phone', methods=['POST'])
def check_phone():
    data = request.get_json()
    
    if not data or 'phone' not in data:
        return jsonify({'message': '缺少手机号'}), 400
    
    user = User.query.filter_by(phone=data['phone']).first()
    
    return jsonify({
        'available': user is None
    }), 200
