import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv
from typing import Optional, Dict, Any

load_dotenv()


def get_env_variable(key: str, default: Optional[str] = None, required: bool = False) -> Optional[str]:
    value = os.environ.get(key, default)
    if required and value is None:
        raise ValueError(f"Environment variable {key} is required but not set")
    return value


def generate_secret_key() -> str:
    return secrets.token_urlsafe(64)


class Config:
    SECRET_KEY = get_env_variable('SECRET_KEY') or generate_secret_key()
    SQLALCHEMY_DATABASE_URI = get_env_variable(
        'DATABASE_URL', 
        'sqlite:///community_care.db'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = get_env_variable('SQLALCHEMY_ECHO', 'false').lower() == 'true'
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
    }
    
    JWT_SECRET_KEY = get_env_variable('JWT_SECRET_KEY') or generate_secret_key()
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        hours=int(get_env_variable('JWT_EXPIRE_HOURS', '24'))
    )
    
    ADMIN_USERNAME = get_env_variable('ADMIN_USERNAME', 'admin')
    ADMIN_PHONE = get_env_variable('ADMIN_PHONE', '')
    ADMIN_EMAIL = get_env_variable('ADMIN_EMAIL', '')
    ADMIN_PASSWORD = get_env_variable('ADMIN_PASSWORD', '')
    ADMIN_FULL_NAME = get_env_variable('ADMIN_FULL_NAME', '系统管理员')
    
    CELERY_BROKER_URL = get_env_variable(
        'CELERY_BROKER_URL', 
        'redis://localhost:6379/0'
    )
    CELERY_RESULT_BACKEND = get_env_variable(
        'CELERY_RESULT_BACKEND', 
        'redis://localhost:6379/0'
    )
    CELERY_ACCEPT_CONTENT = ['json']
    CELERY_TASK_SERIALIZER = 'json'
    CELERY_RESULT_SERIALIZER = 'json'
    CELERY_TIMEZONE = get_env_variable('CELERY_TIMEZONE', 'Asia/Shanghai')
    
    REDIS_URL = get_env_variable('REDIS_URL', 'redis://localhost:6379/0')
    
    CORS_ORIGINS = get_env_variable('CORS_ORIGINS', '*')
    CORS_METHODS = get_env_variable('CORS_METHODS', 'GET,POST,PUT,DELETE,OPTIONS')
    CORS_HEADERS = get_env_variable('CORS_HEADERS', 'Content-Type,Authorization')
    
    LOG_LEVEL = get_env_variable('LOG_LEVEL', 'INFO')
    LOG_FILE = get_env_variable('LOG_FILE')
    
    PUBLIC_SERVICE_TYPES = [
        {'id': 'regular_visit', 'name': '定期探访', 'description': '志愿者定期上门探访，陪伴聊天，了解生活状况'},
        {'id': 'shopping_agent', 'name': '代买代办', 'description': '代买生活用品、代办日常事务'},
        {'id': 'companion_chat', 'name': '陪伴聊天', 'description': '陪伴老人聊天解闷，精神慰藉'},
        {'id': 'home_cleaning', 'name': '家居清洁', 'description': '免费基础家居清洁服务'},
    ]
    
    VALUE_ADDED_SERVICE_TYPES = [
        {'id': 'medical_escort', 'name': '专业陪诊', 'description': '陪同就医、取药、办理手续', 'price': 50.0},
        {'id': 'appliance_cleaning', 'name': '家电清洗', 'description': '空调、洗衣机、油烟机等家电清洗服务', 'price': 80.0},
        {'id': 'haircut_home', 'name': '上门理发', 'description': '专业理发师上门服务', 'price': 30.0},
        {'id': 'meal_delivery', 'name': '营养餐配送', 'description': '健康营养餐配送服务', 'price': 25.0},
        {'id': 'home_repair', 'name': '家居维修', 'description': '小型家居维修服务', 'price': 40.0},
    ]
    
    GRID_SIZE = int(get_env_variable('GRID_SIZE', '5'))
    ALERT_DISTANCE_THRESHOLD = float(get_env_variable('ALERT_DISTANCE_THRESHOLD', '2.0'))
    
    ENVIRONMENT = get_env_variable('FLASK_ENV', 'development')
    DEBUG = ENVIRONMENT == 'development'
    TESTING = ENVIRONMENT == 'testing'
    
    @staticmethod
    def init_app(app) -> None:
        pass


class DevelopmentConfig(Config):
    DEBUG = True
    LOG_LEVEL = 'DEBUG'
    
    @staticmethod
    def init_app(app) -> None:
        super(DevelopmentConfig, DevelopmentConfig).init_app(app)


class TestingConfig(Config):
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    LOG_LEVEL = 'DEBUG'


class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    LOG_LEVEL = 'WARNING'
    
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
        'pool_size': 10,
        'max_overflow': 20,
    }
    
    @staticmethod
    def init_app(app) -> None:
        super(ProductionConfig, ProductionConfig).init_app(app)
        
        if not os.environ.get('SECRET_KEY'):
            import warnings
            warnings.warn(
                "SECRET_KEY is not set in production environment! "
                "This is a security risk. Please set a secure SECRET_KEY "
                "via environment variable."
            )
        
        if not os.environ.get('JWT_SECRET_KEY'):
            import warnings
            warnings.warn(
                "JWT_SECRET_KEY is not set in production environment! "
                "This is a security risk."
            )


config: Dict[str, Any] = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}


def get_config() -> Any:
    env = get_env_variable('FLASK_ENV', 'development')
    return config.get(env, config['default'])
