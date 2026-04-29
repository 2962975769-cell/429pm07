from datetime import datetime
from app import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='user')
    
    full_name = db.Column(db.String(80), nullable=False)
    gender = db.Column(db.String(10), nullable=True)
    age = db.Column(db.Integer, nullable=True)
    address = db.Column(db.String(255), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    is_active = db.Column(db.Boolean, default=True)
    
    elderly_profile = db.relationship('Elderly', backref='user', uselist=False, cascade='all, delete-orphan')
    volunteer_profile = db.relationship('Volunteer', backref='user', uselist=False, cascade='all, delete-orphan')
    
    alerts_sent = db.relationship('Alert', backref='triggered_by', foreign_keys='Alert.triggered_by_id', lazy='dynamic')
    alerts_received = db.relationship('AlertRecipient', backref='user', lazy='dynamic')
    
    orders_as_elderly = db.relationship('ServiceOrder', backref='elderly_user', foreign_keys='ServiceOrder.elderly_id', lazy='dynamic')
    orders_as_volunteer = db.relationship('ServiceOrder', backref='volunteer_user', foreign_keys='ServiceOrder.volunteer_id', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return str(self.id)
    
    def __repr__(self):
        return f'<User {self.username}>'


class Elderly(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    
    is_senior_citizen = db.Column(db.Boolean, default=True)
    is_living_alone = db.Column(db.Boolean, default=False)
    has_difficulty = db.Column(db.Boolean, default=False)
    difficulty_description = db.Column(db.Text, nullable=True)
    
    emergency_contact_name = db.Column(db.String(80), nullable=True)
    emergency_contact_phone = db.Column(db.String(20), nullable=True)
    emergency_contact_relation = db.Column(db.String(20), nullable=True)
    
    medical_conditions = db.Column(db.Text, nullable=True)
    medications = db.Column(db.Text, nullable=True)
    
    grid_id = db.Column(db.Integer, db.ForeignKey('grid.id'), nullable=True)
    
    smart_devices = db.relationship('SmartDevice', backref='elderly', lazy='dynamic')
    alerts = db.relationship('Alert', backref='elderly', lazy='dynamic')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Elderly {self.user.full_name}>'


class Volunteer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    
    is_leader = db.Column(db.Boolean, default=False)
    skills = db.Column(db.Text, nullable=True)
    availability = db.Column(db.String(255), nullable=True)
    rating = db.Column(db.Float, default=5.0)
    completed_services = db.Column(db.Integer, default=0)
    
    group_id = db.Column(db.Integer, db.ForeignKey('volunteer_group.id'), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Volunteer {self.user.full_name}>'


class Grid(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    center_latitude = db.Column(db.Float, nullable=True)
    center_longitude = db.Column(db.Float, nullable=True)
    radius_km = db.Column(db.Float, default=2.0)
    
    community_name = db.Column(db.String(100), nullable=True)
    
    elderly_residents = db.relationship('Elderly', backref='grid', lazy='dynamic')
    volunteer_groups = db.relationship('VolunteerGroup', backref='grid', lazy='dynamic')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Grid {self.name}>'


class VolunteerGroup(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    grid_id = db.Column(db.Integer, db.ForeignKey('grid.id'), nullable=False)
    leader_id = db.Column(db.Integer, db.ForeignKey('volunteer.id'), nullable=True)
    
    volunteers = db.relationship('Volunteer', backref='group', lazy='dynamic')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<VolunteerGroup {self.name}>'


class ServiceType(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    service_code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    
    service_category = db.Column(db.String(20), nullable=False)
    price = db.Column(db.Float, nullable=True)
    estimated_duration = db.Column(db.Integer, nullable=True)
    
    is_active = db.Column(db.Boolean, default=True)
    
    orders = db.relationship('ServiceOrder', backref='service_type', lazy='dynamic')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<ServiceType {self.name}>'


class ServiceOrder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_code = db.Column(db.String(50), unique=True, nullable=False)
    
    elderly_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    volunteer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    service_type_id = db.Column(db.Integer, db.ForeignKey('service_type.id'), nullable=False)
    
    status = db.Column(db.String(20), nullable=False, default='pending')
    
    scheduled_time = db.Column(db.DateTime, nullable=True)
    actual_start_time = db.Column(db.DateTime, nullable=True)
    actual_end_time = db.Column(db.DateTime, nullable=True)
    
    address = db.Column(db.String(255), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    requirements = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    
    price = db.Column(db.Float, nullable=True)
    payment_status = db.Column(db.String(20), default='unpaid')
    
    rating = db.Column(db.Integer, nullable=True)
    feedback = db.Column(db.Text, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<ServiceOrder {self.order_code}>'


class SmartDevice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    device_code = db.Column(db.String(50), unique=True, nullable=False)
    device_type = db.Column(db.String(20), nullable=False)
    
    elderly_id = db.Column(db.Integer, db.ForeignKey('elderly.id'), nullable=False)
    
    name = db.Column(db.String(100), nullable=True)
    location = db.Column(db.String(100), nullable=True)
    
    status = db.Column(db.String(20), default='active')
    battery_level = db.Column(db.Float, nullable=True)
    last_heartbeat = db.Column(db.DateTime, nullable=True)
    
    is_alert_enabled = db.Column(db.Boolean, default=True)
    
    device_data = db.relationship('DeviceData', backref='device', lazy='dynamic', cascade='all, delete-orphan')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<SmartDevice {self.device_code}>'


class DeviceData(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('smart_device.id'), nullable=False)
    
    data_type = db.Column(db.String(50), nullable=False)
    value = db.Column(db.String(255), nullable=True)
    numeric_value = db.Column(db.Float, nullable=True)
    
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    is_alert = db.Column(db.Boolean, default=False)
    
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<DeviceData {self.id}>'


class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    alert_code = db.Column(db.String(50), unique=True, nullable=False)
    
    elderly_id = db.Column(db.Integer, db.ForeignKey('elderly.id'), nullable=False)
    triggered_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    device_id = db.Column(db.Integer, db.ForeignKey('smart_device.id'), nullable=True)
    
    alert_type = db.Column(db.String(50), nullable=False)
    alert_level = db.Column(db.String(20), default='normal')
    
    description = db.Column(db.Text, nullable=True)
    
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    status = db.Column(db.String(20), default='pending')
    acknowledged_at = db.Column(db.DateTime, nullable=True)
    acknowledged_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    
    recipients = db.relationship('AlertRecipient', backref='alert', lazy='dynamic', cascade='all, delete-orphan')
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Alert {self.alert_code}>'


class AlertRecipient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer, db.ForeignKey('alert.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    
    recipient_type = db.Column(db.String(20), nullable=False)
    
    notification_sent = db.Column(db.Boolean, default=False)
    notification_sent_at = db.Column(db.DateTime, nullable=True)
    
    acknowledged = db.Column(db.Boolean, default=False)
    acknowledged_at = db.Column(db.DateTime, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<AlertRecipient {self.id}>'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
