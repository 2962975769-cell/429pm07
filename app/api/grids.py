from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity

from app import db
from app.models import Grid, VolunteerGroup, Volunteer, User, Elderly
from app.utils.geo import calculate_distance, is_in_radius, find_closest_entity

grids = Blueprint('grids', __name__)


@grids.route('', methods=['GET'])
@jwt_required()
def get_all_grids():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    community = request.args.get('community')
    
    query = Grid.query
    
    if community:
        query = query.filter(Grid.community_name.like(f'%{community}%'))
    
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    
    grids_data = []
    for grid in pagination.items:
        grid_data = {
            'id': grid.id,
            'name': grid.name,
            'code': grid.code,
            'description': grid.description,
            'center_latitude': grid.center_latitude,
            'center_longitude': grid.center_longitude,
            'radius_km': grid.radius_km,
            'community_name': grid.community_name,
            'elderly_count': grid.elderly_residents.count(),
            'group_count': grid.volunteer_groups.count(),
            'created_at': grid.created_at.isoformat()
        }
        grids_data.append(grid_data)
    
    return jsonify({
        'grids': grids_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    }), 200


@grids.route('/<int:grid_id>', methods=['GET'])
@jwt_required()
def get_grid(grid_id):
    grid = Grid.query.get_or_404(grid_id)
    
    grid_data = {
        'id': grid.id,
        'name': grid.name,
        'code': grid.code,
        'description': grid.description,
        'center_latitude': grid.center_latitude,
        'center_longitude': grid.center_longitude,
        'radius_km': grid.radius_km,
        'community_name': grid.community_name,
        'created_at': grid.created_at.isoformat()
    }
    
    elderly_list = []
    for elderly in grid.elderly_residents.all():
        user = elderly.user
        elderly_list.append({
            'id': elderly.id,
            'user_id': user.id,
            'full_name': user.full_name,
            'phone': user.phone,
            'address': user.address,
            'latitude': user.latitude,
            'longitude': user.longitude,
            'is_living_alone': elderly.is_living_alone,
            'has_difficulty': elderly.has_difficulty
        })
    grid_data['elderly_residents'] = elderly_list
    
    groups_list = []
    for group in grid.volunteer_groups.all():
        group_data = {
            'id': group.id,
            'name': group.name,
            'code': group.code,
            'description': group.description,
            'leader_id': group.leader_id
        }
        
        if group.leader_id:
            leader_volunteer = Volunteer.query.get(group.leader_id)
            if leader_volunteer:
                leader_user = leader_volunteer.user
                group_data['leader'] = {
                    'id': leader_user.id,
                    'full_name': leader_user.full_name,
                    'phone': leader_user.phone
                }
        
        volunteers_list = []
        for volunteer in group.volunteers.all():
            v_user = volunteer.user
            volunteers_list.append({
                'id': volunteer.id,
                'user_id': v_user.id,
                'full_name': v_user.full_name,
                'phone': v_user.phone,
                'is_leader': volunteer.is_leader,
                'rating': volunteer.rating,
                'completed_services': volunteer.completed_services
            })
        group_data['volunteers'] = volunteers_list
        group_data['volunteer_count'] = len(volunteers_list)
        
        groups_list.append(group_data)
    grid_data['volunteer_groups'] = groups_list
    
    return jsonify(grid_data), 200


@grids.route('', methods=['POST'])
@jwt_required()
def create_grid():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    data = request.get_json()
    
    if not data or 'name' not in data or 'code' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if Grid.query.filter_by(code=data['code']).first():
        return jsonify({'message': '网格代码已存在'}), 400
    
    grid = Grid(
        name=data['name'],
        code=data['code'],
        description=data.get('description'),
        center_latitude=data.get('center_latitude'),
        center_longitude=data.get('center_longitude'),
        radius_km=data.get('radius_km', 2.0),
        community_name=data.get('community_name')
    )
    
    db.session.add(grid)
    
    try:
        db.session.commit()
        return jsonify({
            'message': '网格创建成功',
            'grid': {
                'id': grid.id,
                'name': grid.name,
                'code': grid.code
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '创建失败', 'error': str(e)}), 500


@grids.route('/<int:grid_id>', methods=['PUT'])
@jwt_required()
def update_grid(grid_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role != 'admin':
        return jsonify({'message': '权限不足'}), 403
    
    grid = Grid.query.get_or_404(grid_id)
    data = request.get_json()
    
    if 'name' in data:
        grid.name = data['name']
    if 'description' in data:
        grid.description = data['description']
    if 'center_latitude' in data:
        grid.center_latitude = data['center_latitude']
    if 'center_longitude' in data:
        grid.center_longitude = data['center_longitude']
    if 'radius_km' in data:
        grid.radius_km = data['radius_km']
    if 'community_name' in data:
        grid.community_name = data['community_name']
    
    try:
        db.session.commit()
        return jsonify({'message': '网格更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@grids.route('/groups', methods=['POST'])
@jwt_required()
def create_group():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    data = request.get_json()
    
    if not data or 'name' not in data or 'code' not in data or 'grid_id' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    if VolunteerGroup.query.filter_by(code=data['code']).first():
        return jsonify({'message': '小组代码已存在'}), 400
    
    grid = Grid.query.get(data['grid_id'])
    if not grid:
        return jsonify({'message': '网格不存在'}), 404
    
    group = VolunteerGroup(
        name=data['name'],
        code=data['code'],
        description=data.get('description'),
        grid_id=data['grid_id'],
        leader_id=data.get('leader_id')
    )
    
    db.session.add(group)
    
    try:
        db.session.commit()
        return jsonify({
            'message': '志愿小组创建成功',
            'group': {
                'id': group.id,
                'name': group.name,
                'code': group.code
            }
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '创建失败', 'error': str(e)}), 500


@grids.route('/groups/<int:group_id>', methods=['PUT'])
@jwt_required()
def update_group(group_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    group = VolunteerGroup.query.get_or_404(group_id)
    data = request.get_json()
    
    if 'name' in data:
        group.name = data['name']
    if 'description' in data:
        group.description = data['description']
    if 'leader_id' in data:
        group.leader_id = data['leader_id']
    
    try:
        db.session.commit()
        return jsonify({'message': '志愿小组更新成功'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '更新失败', 'error': str(e)}), 500


@grids.route('/groups/<int:group_id>/add-volunteer', methods=['POST'])
@jwt_required()
def add_volunteer_to_group(group_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    group = VolunteerGroup.query.get_or_404(group_id)
    data = request.get_json()
    
    if not data or 'volunteer_id' not in data:
        return jsonify({'message': '缺少志愿者ID'}), 400
    
    volunteer = Volunteer.query.get(data['volunteer_id'])
    if not volunteer:
        return jsonify({'message': '志愿者不存在'}), 404
    
    volunteer.group_id = group_id
    
    try:
        db.session.commit()
        return jsonify({'message': '志愿者已添加到小组'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@grids.route('/assign-elderly', methods=['POST'])
@jwt_required()
def assign_elderly_to_grid():
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    
    if user.role not in ['admin', 'volunteer']:
        return jsonify({'message': '权限不足'}), 403
    
    data = request.get_json()
    
    if not data or 'elderly_id' not in data or 'grid_id' not in data:
        return jsonify({'message': '缺少必要参数'}), 400
    
    elderly = Elderly.query.get(data['elderly_id'])
    if not elderly:
        return jsonify({'message': '老人不存在'}), 404
    
    grid = Grid.query.get(data['grid_id'])
    if not grid:
        return jsonify({'message': '网格不存在'}), 404
    
    elderly.grid_id = data['grid_id']
    
    try:
        db.session.commit()
        return jsonify({'message': '老人已分配到网格'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': '操作失败', 'error': str(e)}), 500


@grids.route('/find-closest-group', methods=['POST'])
@jwt_required()
def find_closest_group():
    data = request.get_json()
    
    if not data or 'latitude' not in data or 'longitude' not in data:
        return jsonify({'message': '缺少坐标参数'}), 400
    
    target_lat = data['latitude']
    target_lon = data['longitude']
    
    all_groups = VolunteerGroup.query.join(Grid).all()
    
    closest_group = None
    min_distance = float('inf')
    
    for group in all_groups:
        grid = group.grid
        if grid and grid.center_latitude and grid.center_longitude:
            distance = calculate_distance(
                target_lat, target_lon,
                grid.center_latitude, grid.center_longitude
            )
            
            if distance < min_distance:
                min_distance = distance
                closest_group = group
    
    if closest_group:
        grid = closest_group.grid
        group_data = {
            'id': closest_group.id,
            'name': closest_group.name,
            'code': closest_group.code,
            'description': closest_group.description,
            'grid': {
                'id': grid.id,
                'name': grid.name,
                'community_name': grid.community_name
            } if grid else None,
            'distance_km': min_distance
        }
        
        if closest_group.leader_id:
            leader = Volunteer.query.get(closest_group.leader_id)
            if leader:
                group_data['leader'] = {
                    'id': leader.user.id,
                    'full_name': leader.user.full_name,
                    'phone': leader.user.phone
                }
        
        return jsonify({
            'found': True,
            'group': group_data
        }), 200
    
    return jsonify({
        'found': False,
        'message': '未找到附近的志愿小组'
    }), 200
