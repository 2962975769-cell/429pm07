from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_bcrypt import Bcrypt
from flask_jwt_extended import JWTManager

from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
bcrypt = Bcrypt()
jwt = JWTManager()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    db.init_app(app)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    jwt.init_app(app)
    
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
    
    with app.app_context():
        db.create_all()
    
    return app
