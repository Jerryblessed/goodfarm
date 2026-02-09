# app/routes/auth.py
from flask import Blueprint, render_template, redirect, url_for, request, flash, session
from flask_login import login_user, logout_user, login_required
from werkzeug.security import generate_password_hash, check_password_hash
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from app import db
from app.models import User
from config import Config

bp = Blueprint('auth', __name__)

@bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if password != confirm_password:
            flash('Passwords do not match')
            return redirect(request.url)
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered')
            return redirect(url_for('auth.login'))
        
        user = User(
            email=email,
            password_hash=generate_password_hash(password)
        )
        db.session.add(user)
        db.session.commit()
        
        login_user(user)
        return redirect(url_for('main.dashboard'))
    
    return render_template('auth.html', 
                         title="Create Account", 
                         btn_text="Sign Up",
                         is_register=True,
                         link_url="/login",
                         link_text="Already have an account? Login")

@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        user = User.query.filter_by(email=email).first()
        
        if user and user.password_hash and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('main.dashboard'))
        
        flash('Invalid credentials')
    
    return render_template('auth.html',
                         title="Login",
                         btn_text="Sign In",
                         is_register=False,
                         link_url="/register",
                         link_text="Don't have an account? Sign up")

@bp.route('/google_login')
def google_login():
    try:
        flow = Flow.from_client_secrets_file(
            Config.CLIENT_SECRETS_FILE,
            scopes=Config.SCOPES_LOGIN,
            redirect_uri=url_for('auth.google_callback', _external=True)
        )
        auth_url, state = flow.authorization_url(prompt='consent')
        session['oauth_state'] = state
        return redirect(auth_url)
    except Exception as e:
        flash(f'Google login error: {str(e)}')
        return redirect(url_for('auth.login'))

@bp.route('/callback')
def google_callback():
    try:
        flow = Flow.from_client_secrets_file(
            Config.CLIENT_SECRETS_FILE,
            scopes=Config.SCOPES_LOGIN,
            state=session.get('oauth_state'),
            redirect_uri=url_for('auth.google_callback', _external=True)
        )
        flow.fetch_token(authorization_response=request.url)
        
        creds = flow.credentials
        user_info = build('oauth2', 'v2', credentials=creds).userinfo().get().execute()
        
        email = user_info.get('email')
        google_id = user_info.get('id')
        
        user = User.query.filter_by(email=email).first()
        
        if not user:
            user = User(
                email=email,
                google_id=google_id
            )
            db.session.add(user)
            db.session.commit()
        elif not user.google_id:
            user.google_id = google_id
            db.session.commit()
        
        login_user(user)
        return redirect(url_for('main.dashboard'))
    except Exception as e:
        flash(f'Authentication failed: {str(e)}')
        return redirect(url_for('auth.login'))

@bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.index'))

@bp.route('/clear')
def clear_session():
    session.clear()
    return "Session Wiped"