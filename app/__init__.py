from flask import Flask, request
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager
from flask_cors import CORS
import logging
import uuid
from datetime import datetime

from config import get_config
from app.utils.logging_config import setup_logging, StructuredLogger

db = SQLAlchemy()
login_manager = LoginManager()
bcrypt = Bcrypt()
jwt = JWTManager()
cors = CORS()


def create_app(config_class=None):
    if config_class is None:
        config_class = get_config()
    
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    setup_logging(
        level=app.config.get('LOG_LEVEL', 'INFO'),
        log_file=app.config.get('LOG_FILE'),
        json_format=app.config.get('ENVIRONMENT') == 'production',
        app_name='community-care-platform'
    )
    
    logger = logging.getLogger(__name__)
    logger.info(f"Starting application in {app.config.get('ENVIRONMENT')} mode")
    
    db.init_app(app)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    
    cors_origins = app.config.get('CORS_ORIGINS', '*')
    cors_methods = app.config.get('CORS_METHODS', 'GET,POST,PUT,DELETE,OPTIONS').split(',')
    cors_headers = app.config.get('CORS_HEADERS', 'Content-Type,Authorization').split(',')
    
    CORS(app, 
         resources={
             r"/api/*": {
                 "origins": cors_origins,
                 "methods": cors_methods,
                 "allow_headers": cors_headers,
                 "supports_credentials": True
             }
         })
    
    from app.utils.exceptions import register_error_handlers, handle_jwt_errors
    register_error_handlers(app)
    handle_jwt_errors(jwt)
    
    @app.before_request
    def before_request():
        request_id = str(uuid.uuid4())[:8]
        request.request_id = request_id
        
        user_agent = request.headers.get('User-Agent', '')
        client_ip = request.remote_addr
        
        logger.debug(
            f"Request [{request_id}] {request.method} {request.path} | "
            f"IP: {client_ip} | "
            f"User-Agent: {user_agent[:100] if len(user_agent) > 100 else user_agent}"
        )
    
    @app.after_request
    def after_request(response):
        if hasattr(request, 'request_id'):
            response.headers['X-Request-ID'] = request.request_id
        
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        
        if app.config.get('ENVIRONMENT') == 'development':
            logger.debug(
                f"Response [{getattr(request, 'request_id', 'N/A')}] "
                f"{request.method} {request.path} -> {response.status_code}"
            )
        
        return response
    
    from app.api.auth import auth
    from app.api.users import users
    from app.api.grids import grids
    from app.api.services import services
    from app.api.orders import orders
    from app.api.devices import devices
    from app.api.alerts import alerts
    
    app.register_blueprint(auth, url_prefix='/api/auth')
    app.register_blueprint(users, url_prefix='/api/users')
    app.register_blueprint(grids, url_prefix='/api/grids')
    app.register_blueprint(services, url_prefix='/api/services')
    app.register_blueprint(orders, url_prefix='/api/orders')
    app.register_blueprint(devices, url_prefix='/api/devices')
    app.register_blueprint(alerts, url_prefix='/api/alerts')
    
    from app.cli import register_cli
    register_cli(app)
    
    config_class.init_app(app)
    
    @app.route('/')
    def index():
        from app.utils.response import ApiResponseBuilder
        return ApiResponseBuilder.success(data={
            'name': '邻里互助空巢老人志愿服务平台',
            'version': '1.0.0',
            'description': '基于"公益+普惠"双轨制运营模式与"网格化"响应机制的社区养老服务平台',
            'environment': app.config.get('ENVIRONMENT'),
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
        }).to_json(), 200
    
    @app.route('/health')
    def health_check():
        from app.utils.response import ApiResponseBuilder
        try:
            db.session.execute('SELECT 1')
            db_ok = True
        except Exception as e:
            db_ok = False
            logger.error(f"Database health check failed: {str(e)}")
        
        health_status = {
            'status': 'healthy' if db_ok else 'degraded',
            'timestamp': datetime.utcnow().isoformat() + 'Z',
            'services': {
                'database': 'healthy' if db_ok else 'unhealthy',
                'api': 'healthy'
            },
            'version': '1.0.0',
            'environment': app.config.get('ENVIRONMENT')
        }
        
        if not db_ok:
            return ApiResponseBuilder.error(
                code=503,
                message='Service Unavailable',
                data=health_status
            ).to_json(), 503
        
        return ApiResponseBuilder.success(data=health_status).to_json(), 200
    
    @app.route('/ready')
    def ready_check():
        from app.utils.response import ApiResponseBuilder
        
        try:
            db.session.execute('SELECT 1')
            ready = True
        except Exception:
            ready = False
        
        if ready:
            return ApiResponseBuilder.success(data={
                'ready': True,
                'message': 'Service is ready'
            }).to_json(), 200
        else:
            return ApiResponseBuilder.error(
                code=503,
                message='Service not ready',
                data={'ready': False}
            ).to_json(), 503
    
    return app


from app.models import User, load_user
