# app/tasks.py
import imaplib
import smtplib
import email as email_lib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from celery import Celery
from celery.schedules import crontab
from datetime import datetime
import json
from flask import current_app
from app import db, celery as celery_app
from app.models import UserFarms, Notifications, MarketPriceLogs
from app.utils.email import send_notification_email
from config import Config
from google import genai
from google.genai import types

genai_client = genai.Client(api_key=Config.GEMINI_API_KEY)

@celery_app.task(bind=True, max_retries=3)
def autonomous_weather_check(self, farm_id):
    try:
        from app import create_app
        app = create_app()
        with app.app_context():
            farm = UserFarms.query.get(farm_id)
            if not farm or farm.status != 'active':
                return
            
            location = farm.location or farm.user.location
            history = json.loads(farm.conversation_history_json) if farm.conversation_history_json else []
            
            prompt = f"""Search Google for current weather in {location}. 
            Should I notify the farmer of {farm.category.name} for any risks today? 

            IMPORTANT: You must include the current temperature (e.g. 28°C) clearly in the 'message' field.

            Return JSON: {{
                'notify': bool, 
                'title': 'Weather Update', 
                'message': 'The current temperature is 28°C with partly cloudy skies...', 
                'priority': 'low', 
                'action': 'Ensure irrigation is active if temp exceeds 30°C'
            }}"""
            response = genai_client.models.generate_content(
                model="gemini-3-pro-preview",
                contents=[types.Content(role="user", parts=[types.Part(text=prompt)])],
                config=types.GenerateContentConfig(
                    tools=[{"google_search": {}}],
                    response_mime_type="application/json"
                )
            )
            
            result = json.loads(response.text)
            if result.get('notify'):
                notif = Notifications(
                    farm_id=farm_id, type='weather',
                    title=result.get('title'), message=result.get('message'),
                    priority=result.get('priority'), action_recommended=result.get('action')
                )
                db.session.add(notif)
                if result.get('priority') in ['high', 'critical'] and farm.email_updates_enabled:
                    send_notification_email(farm, notif)
            
            farm.last_weather_check = datetime.utcnow()
            db.session.commit()
    except Exception as exc:
        raise self.retry(exc=exc, countdown=300)

@celery_app.task(bind=True, max_retries=3)
def autonomous_price_check(self, farm_id):
    try:
        from app import create_app
        app = create_app()
        with app.app_context():
            farm = UserFarms.query.get(farm_id)
            if not farm or farm.status != 'active':
                return

            location = farm.location or farm.user.location
            
            prev_log = MarketPriceLogs.query.filter_by(
                category_id=farm.category_id
            ).order_by(MarketPriceLogs.checked_at.desc()).first()
            
            prompt = f"""Task: Use Google Search to find current market price for {farm.category.name} in {location}.

Search for: "{farm.category.name} price per kg {location} market today"

Provide:
- Current price (with currency)
- Trend compared to last week (rising/falling/stable)
- Recommended selling strategy
- Best time to sell (if applicable)

Previous price: {prev_log.price if prev_log else 'Unknown'}

Return JSON: {{"price": "...", "trend": "...", "recommendation": "...", "notify": true/false, "priority": "..."}}"""

            response = genai_client.models.generate_content(
                model="gemini-3-pro-preview",
                contents=[types.Content(role="user", parts=[types.Part(text=prompt)])],
                config=types.GenerateContentConfig(
                    thinking_config=types.ThinkingConfig(thinking_level="high"),
                    tools=[{"google_search": {}}],
                    response_mime_type="application/json"
                )
            )
            
            result = json.loads(response.text)
            
            price_log = MarketPriceLogs(
                category_id=farm.category_id,
                location=location,
                price=result.get('price', 'N/A'),
                trend=result.get('trend', 'stable')
            )
            db.session.add(price_log)
            
            if result.get('notify'):
                notification = Notifications(
                    farm_id=farm_id,
                    type='price',
                    title=f"💰 Market Update: {farm.category.name}",
                    message=result.get('recommendation', ''),
                    priority=result.get('priority', 'low'),
                    action_recommended=f"Current price: {result.get('price')}"
                )
                db.session.add(notification)
                
                if result.get('priority') in ['high', 'critical']:
                    send_notification_email(farm, notification)
                    notification.email_sent = True
            
            thought_sig = farm.last_thought_signature
            for part in response.candidates[0].content.parts:
                if hasattr(part, 'thought_signature') and part.thought_signature:
                    thought_sig = part.thought_signature
                    break
            
            farm.last_thought_signature = thought_sig
            farm.last_price_check = datetime.utcnow()
            farm.updated_at = datetime.utcnow()
            db.session.commit()
            
    except Exception as exc:
        print(f"Price check error: {exc}")
        raise self.retry(exc=exc, countdown=600)

@celery_app.task
def growth_stage_update(farm_id):
    from app import create_app
    app = create_app()
    with app.app_context():
        farm = UserFarms.query.get(farm_id)
        if not farm or farm.status != 'active':
            return
        
        days_elapsed = (datetime.now().date() - farm.start_date).days
        
        if farm.category.growth_flow_json:
            growth_flow = json.loads(farm.category.growth_flow_json)
            stages = growth_flow.get('growth_stages', [])
            
            for stage in stages:
                day_range = stage.get('days', '0-0')
                if '-' in day_range:
                    start, end = map(int, day_range.split('-'))
                    if start <= days_elapsed <= end:
                        if farm.current_stage != stage['name']:
                            farm.current_stage = stage['name']
                            
                            notification = Notifications(
                                farm_id=farm_id,
                                type='care',
                                title=f"🌱 Growth Update: {stage['name']}",
                                message=stage.get('care_tips', f"Your {farm.category.name} has entered {stage['name']} stage."),
                                priority='medium'
                            )
                            db.session.add(notification)
                            break
            
            db.session.commit()

@celery_app.task
def check_all_farms_weather():
    from app import create_app
    app = create_app()
    with app.app_context():
        active_farms = UserFarms.query.filter_by(status='active').all()
        for farm in active_farms:
            autonomous_weather_check.delay(farm.id)

@celery_app.task
def check_all_farms_prices():
    from app import create_app
    app = create_app()
    with app.app_context():
        active_farms = UserFarms.query.filter_by(status='active').all()
        for farm in active_farms:
            autonomous_price_check.delay(farm.id)

@celery_app.task
def update_all_growth_stages():
    from app import create_app
    app = create_app()
    with app.app_context():
        active_farms = UserFarms.query.filter_by(status='active').all()
        for farm in active_farms:
            growth_stage_update.delay(farm.id)

@celery_app.task
def process_email_replies():
    try:
        from app import create_app
        from app.models import User
        from app.routes.farm import chat_with_farm_ai
        
        app = create_app()
        
        mail = imaplib.IMAP4_SSL(Config.IMAP_SERVER)
        mail.login(Config.EMAIL_USER, Config.EMAIL_PASS)
        mail.select("inbox")
        
        _, data = mail.search(None, 'UNSEEN')
        for mail_id in data[0].split():
            _, msg_data = mail.fetch(mail_id, "(RFC822)")
            email_msg = email_lib.message_from_bytes(msg_data[0][1])
            
            sender_raw = email_msg.get("From")
            email_addr = sender_raw.split('<')[1].split('>')[0] if '<' in sender_raw else sender_raw
            
            body = ""
            if email_msg.is_multipart():
                for part in email_msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_payload(decode=True).decode()
            else:
                body = email_msg.get_payload(decode=True).decode()

            with app.app_context():
                user = User.query.filter_by(email=email_addr).first()
                if user:
                    farm = UserFarms.query.filter_by(user_id=user.id, status='active').order_by(UserFarms.updated_at.desc()).first()
                    
                    if farm:
                        ai_response, _, _ = chat_with_farm_ai(farm, body)
                        
                        reply = MIMEMultipart()
                        reply['Subject'] = f"Re: Goodfarm Update - {farm.category.name}"
                        reply['To'] = email_addr
                        reply['From'] = Config.EMAIL_USER
                        reply.attach(MIMEText(ai_response, 'plain'))
                        
                        with smtplib.SMTP_SSL(Config.SMTP_SERVER, Config.SMTP_PORT) as server:
                            server.login(Config.EMAIL_USER, Config.EMAIL_PASS)
                            server.sendmail(Config.EMAIL_USER, email_addr, reply.as_string())
        mail.logout()
    except Exception as e:
        print(f"Email Processor Error: {e}")

@celery_app.on_after_configure.connect
def setup_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        21600.0,
        check_all_farms_weather.s(),
        name='weather-check-all-farms'
    )
    
    sender.add_periodic_task(
        crontab(hour=8, minute=0),
        check_all_farms_prices.s(),
        name='price-check-all-farms'
    )
    
    sender.add_periodic_task(
        crontab(day_of_week=0, hour=0, minute=0),
        update_all_growth_stages.s(),
        name='growth-stage-update-all'
    )
    
    sender.add_periodic_task(
        300.0,
        process_email_replies.s(),
        name='process-email-replies'
    )