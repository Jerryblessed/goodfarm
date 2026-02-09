# app/routes/main.py
from flask import Blueprint, render_template
from flask_login import login_required, current_user
from datetime import datetime
from app.models import UserFarms

bp = Blueprint('main', __name__)

@bp.route('/')
def index():
    return render_template('landing.html')

@bp.route('/dashboard')
@login_required
def dashboard():
    farms = UserFarms.query.filter_by(user_id=current_user.id).order_by(UserFarms.created_at.desc()).all()
    return render_template('dashboard.html', farms=farms, now=datetime.now().date())