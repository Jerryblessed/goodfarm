# app/utils/email.py
import smtplib
import imaplib
import email as email_lib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import json
from app import db
from config import Config

def send_notification_email(farm, notification):
    try:
        msg = MIMEMultipart()
        msg['From'] = Config.EMAIL_USER
        msg['To'] = farm.user.email
        msg['Subject'] = f"🌾 Goodfarm Alert: {notification.title}"
        
        link = f"http://localhost:5000/farm/{farm.share_token}"
        
        body = f"""Hello,

{notification.message}

Farm: {farm.category.name}
Current Stage: {farm.current_stage}
Days Elapsed: {(datetime.now().date() - farm.start_date).days}

Recommended Action: {notification.action_recommended}

You can reply to this email to update your farm or ask questions.

View your farm dashboard: {link}

Best regards,
Goodfarm Autonomous System
"""
        msg.attach(MIMEText(body, 'plain'))
        
        server = smtplib.SMTP_SSL(Config.SMTP_SERVER, Config.SMTP_PORT)
        server.login(Config.EMAIL_USER, Config.EMAIL_PASS)
        server.sendmail(Config.EMAIL_USER, farm.user.email, msg.as_string())
        server.quit()
        
        try:
            history = json.loads(farm.conversation_history_json) if farm.conversation_history_json else []
            
            history.append({
                "sender": "ai",
                "text": f"📧 **EMAIL SENT:** {notification.title}\n\n{notification.message}\n\n**Action:** {notification.action_recommended}",
                "timestamp": datetime.now().strftime("%I:%M %p")
            })
            
            farm.conversation_history_json = json.dumps(history)
            db.session.commit()
        except Exception as db_e:
            print(f"Error logging email to chat: {db_e}")
        
        return True
    except Exception as e:
        print(f"Email send error: {e}")
        return False