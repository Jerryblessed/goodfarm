# app/__init__.py
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_admin import Admin
from celery import Celery
import redis
from config import Config

db = SQLAlchemy()
login_manager = LoginManager()
celery = Celery(__name__, broker=Config.broker_url)
redis_client = redis.Redis(host='localhost', port=6379, db=1, decode_responses=True)

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    
    celery.conf.update(app.config)
    
    celery.autodiscover_tasks(['app']) # <--- ADD THIS LINE
    
    from app.routes import auth, main, api, farm
    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(farm.bp)
    
    from app.models import User, GlobalCategories, UserFarms, Notifications, MarketPriceLogs
    from flask_admin.contrib.sqla import ModelView
    
    class SecureModelView(ModelView):
        def is_accessible(self):
            from flask_login import current_user
            return current_user.is_authenticated and current_user.is_admin
        
        def inaccessible_callback(self, name, **kwargs):
            from flask import redirect, url_for
            return redirect(url_for('auth.login'))
    
    admin = Admin(app, name='Goodfarm Admin')
    admin.add_view(SecureModelView(User, db.session))
    admin.add_view(SecureModelView(GlobalCategories, db.session))
    admin.add_view(SecureModelView(UserFarms, db.session))
    admin.add_view(SecureModelView(Notifications, db.session))
    admin.add_view(SecureModelView(MarketPriceLogs, db.session))
    
    with app.app_context():
        db.create_all()
    
    return app