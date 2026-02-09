# app/models.py
from datetime import datetime
import uuid
from flask_login import UserMixin
from app import db, login_manager

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=True)
    google_id = db.Column(db.String(100), unique=True, nullable=True)
    location = db.Column(db.String(100), default="Lagos, Nigeria")
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    farms = db.relationship('UserFarms', backref='user', lazy=True, cascade='all, delete-orphan')

class GlobalCategories(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(10), nullable=False)
    drive_image_filename = db.Column(db.String(200))
    is_custom = db.Column(db.Boolean, default=False)
    scientific_name = db.Column(db.String(200))
    growth_flow_json = db.Column(db.Text)
    market_category = db.Column(db.String(50))
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class UserFarms(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    share_token = db.Column(db.String(36), unique=True, default=lambda: str(uuid.uuid4()))
    
    category_id = db.Column(db.Integer, db.ForeignKey('global_categories.id'), nullable=False)
    
    start_method = db.Column(db.String(20))
    start_date = db.Column(db.Date, nullable=False)
    current_stage = db.Column(db.String(50))
    
    location = db.Column(db.String(100))
    conversation_history_json = db.Column(db.Text)
    last_thought_signature = db.Column(db.Text)
    breadcrumb_json = db.Column(db.Text)
    
    status = db.Column(db.String(20), default="active")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    category = db.relationship('GlobalCategories', backref='farms')
    notifications = db.relationship('Notifications', backref='farm', lazy=True, cascade='all, delete-orphan')

    email_updates_enabled = db.Column(db.Boolean, default=True)
    last_weather_check = db.Column(db.DateTime)
    last_price_check = db.Column(db.DateTime)

class Notifications(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    farm_id = db.Column(db.Integer, db.ForeignKey('user_farms.id'), nullable=False)
    
    type = db.Column(db.String(20))
    title = db.Column(db.String(200))
    message = db.Column(db.Text)
    priority = db.Column(db.String(20))
    action_recommended = db.Column(db.String(500))
    
    is_read = db.Column(db.Boolean, default=False)
    email_sent = db.Column(db.Boolean, default=False)
    thought_signature_context = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class MarketPriceLogs(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('global_categories.id'), nullable=False)
    location = db.Column(db.String(100))
    price = db.Column(db.String(50))
    source_url = db.Column(db.String(500))
    trend = db.Column(db.String(20))
    checked_at = db.Column(db.DateTime, default=datetime.utcnow)