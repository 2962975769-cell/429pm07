import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'community-care-secret-key-2024')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///community_care.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY', 'jwt-community-care-secret-2024')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)
    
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
    
    GRID_SIZE = 5
    ALERT_DISTANCE_THRESHOLD = 2.0
