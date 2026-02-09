# config.py
import os
from dotenv import load_dotenv

# Load the .env file
load_dotenv()

class Config:
    # Flask Settings
    SECRET_KEY = os.environ.get("SECRET_KEY", "fallback_secret_key_123")
    SQLALCHEMY_DATABASE_URI = 'sqlite:///goodfarm.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = 'temp_uploads'
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
    
    # Celery (Lowercase to fix deprecation warning)
    broker_url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    result_backend = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    
    # Google Drive & OAuth
    PUBLIC_API_KEY = os.environ.get("PUBLIC_API_KEY")
    DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID")
    CLIENT_SECRETS_FILE = "credentials.json"
    SCOPES_DRIVE = ['https://www.googleapis.com/auth/drive']
    SCOPES_LOGIN = [
        'openid', 
        'https://www.googleapis.com/auth/userinfo.email', 
        'https://www.googleapis.com/auth/userinfo.profile'
    ]
    
    # Email Settings
    EMAIL_USER = os.environ.get("EMAIL_USER")
    EMAIL_PASS = os.environ.get("EMAIL_PASS")
    SMTP_SERVER = 'smtp.gmail.com'
    SMTP_PORT = 465
    IMAP_SERVER = 'imap.gmail.com'
    
    # AI Engine
    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')

# Global Environment tweaks
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
os.makedirs('temp_uploads', exist_ok=True)