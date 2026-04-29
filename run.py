from app import create_app, db
from app.models import (
    User, Elderly, Volunteer, Grid, VolunteerGroup,
    ServiceType, ServiceOrder, SmartDevice, DeviceData,
    Alert, AlertRecipient
)
from config import Config

app = create_app()


@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'User': User,
        'Elderly': Elderly,
        'Volunteer': Volunteer,
        'Grid': Grid,
        'VolunteerGroup': VolunteerGroup,
        'ServiceType': ServiceType,
        'ServiceOrder': ServiceOrder,
        'SmartDevice': SmartDevice,
        'DeviceData': DeviceData,
        'Alert': Alert,
        'AlertRecipient': AlertRecipient
    }


@app.cli.command()
def init_db():
    db.create_all()
    print('数据库初始化完成')


@app.cli.command()
def seed_data():
    admin = User.query.filter_by(role='admin').first()
    if not admin:
        admin = User(
            username='admin',
            phone='13800138000',
            email='admin@community-care.com',
            role='admin',
            full_name='系统管理员'
        )
        admin.set_password('admin123')
        db.session.add(admin)
    
    for service in Config.PUBLIC_SERVICE_TYPES:
        existing = ServiceType.query.filter_by(
            service_code=service['id']
        ).first()
        if not existing:
            new_service = ServiceType(
                service_code=service['id'],
                name=service['name'],
                description=service['description'],
                service_category='public',
                price=0.0,
                is_active=True
            )
            db.session.add(new_service)
    
    for service in Config.VALUE_ADDED_SERVICE_TYPES:
        existing = ServiceType.query.filter_by(
            service_code=service['id']
        ).first()
        if not existing:
            new_service = ServiceType(
                service_code=service['id'],
                name=service['name'],
                description=service['description'],
                service_category='value_added',
                price=service['price'],
                is_active=True
            )
            db.session.add(new_service)
    
    try:
        db.session.commit()
        print('基础数据初始化完成')
    except Exception as e:
        db.session.rollback()
        print(f'数据初始化失败: {e}')


@app.route('/')
def index():
    return {
        'name': '邻里互助空巢老人志愿服务平台',
        'version': '1.0.0',
        'description': '基于"公益+普惠"双轨制运营模式与"网格化"响应机制的社区养老服务平台',
        'features': [
            '公益服务：免费基础志愿服务（定期探访、代买代办等）',
            '普惠服务：价格亲民的增值服务（专业陪诊、家电清洗等）',
            '网格化响应："1+N"志愿小组模式',
            '安全监测：智能设备集成，自动预警通知'
        ],
        'api_docs': {
            'auth': '/api/auth - 用户认证',
            'users': '/api/users - 用户管理',
            'grids': '/api/grids - 网格化管理',
            'services': '/api/services - 服务管理',
            'orders': '/api/orders - 订单管理',
            'devices': '/api/devices - 智能设备',
            'alerts': '/api/alerts - 预警通知'
        }
    }, 200


@app.route('/health')
def health_check():
    return {
        'status': 'healthy',
        'message': '服务运行正常'
    }, 200


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
