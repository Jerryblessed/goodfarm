# app/routes/farm.py
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session
from flask_login import login_required, login_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
import json
import os
import uuid
import mimetypes
from app import db
from app.models import UserFarms, GlobalCategories, Notifications, MarketPriceLogs, User
from app.utils.gemini import chat_with_farm_ai
from app.tasks import autonomous_weather_check, autonomous_price_check
from app.utils.email import send_notification_email
from config import Config
from google import genai
from google.genai import types

bp = Blueprint('farm', __name__)

genai_client = genai.Client(api_key=Config.GEMINI_API_KEY)

@bp.route('/farm/<string:farm_token>')
@login_required
def farm_detail(farm_token):
    farm = UserFarms.query.filter_by(share_token=farm_token).first_or_404()
    
    # 1. Get latest Price (Already working for you)
    price_log = MarketPriceLogs.query.filter_by(category_id=farm.category_id)\
        .order_by(MarketPriceLogs.checked_at.desc()).first()
    price_val = price_log.price if price_log else "--"
    
    # 2. Get latest Action
    notif = Notifications.query.filter_by(farm_id=farm.id)\
        .order_by(Notifications.created_at.desc()).first()
    action_val = notif.action_recommended if notif else "Analyzing..."
    
    # 3. FIX FOR TEMP: Look for the latest weather-specific notification
    temp_val = "--°C"
    weather_notif = Notifications.query.filter_by(farm_id=farm.id, type='weather')\
        .order_by(Notifications.created_at.desc()).first()
    
    if weather_notif:
        # We look for the "Action Recommended" field which often contains the temp 
        # or we try to find a number followed by 'C' in the message
        import re
        match = re.search(r'(\d+°C|\d+ C|\d+°F)', weather_notif.message)
        if match:
            temp_val = match.group(1)
        else:
            temp_val = "See Alert" # Fallback if no number found

    days_elapsed = (datetime.now().date() - farm.start_date).days
    return render_template('farm_detail.html', 
                         farm=farm, 
                         days_elapsed=days_elapsed,
                         now=datetime.utcnow(),
                         p_price=price_val,
                         p_action=action_val,
                         p_temp=temp_val)
    
@bp.route('/api/farm/<string:farm_token>/chat', methods=['POST'])
@login_required
def farm_chat(farm_token):
    farm = UserFarms.query.filter_by(share_token=farm_token).first_or_404()
    
    message = request.form.get('message', '')
    image_file = request.files.get('image')
    
    media_url = None
    media_mime = None
    image_bytes = None
    
    if image_file:
        ext = secure_filename(image_file.filename).split('.')[-1]
        filename = f"{uuid.uuid4()}.{ext}"
        media_path = os.path.join(Config.UPLOAD_FOLDER, filename)
        image_file.save(media_path)
        
        media_url = f"/api/uploads/{filename}"
        media_mime = image_file.content_type
        
        with open(media_path, "rb") as f:
            image_bytes = f.read()

    history = json.loads(farm.conversation_history_json) if farm.conversation_history_json else []
    
    user_entry = {
        "sender": "user",
        "text": message,
        "media_url": media_url,
        "mimetype": media_mime,
        "timestamp": datetime.now().strftime("%I:%M %p")
    }
    history.append(user_entry)

    gemini_history = []
    for h in history[:-1]:
        role = "user" if h['sender'] == 'user' else "model"
        parts = [types.Part(text=h.get('text', ''))]
        gemini_history.append(types.Content(role=role, parts=parts))
    
    current_parts = []
    if message: 
        current_parts.append(types.Part(text=message))
    
    if image_bytes: 
        current_parts.append(types.Part(inline_data=types.Blob(mime_type=media_mime, data=image_bytes)))
        current_parts.append(types.Part(text="Analyze this media (image or video). What is happening? Is there an issue with the farm/livestock?"))
    
    system_instruction = f"""
    You are the Farm Assistant. 
    1. Answer the user's question helpfuly.
    2. Analyze any images provided.
    3. ALWAYS use Google Search to find the CURRENT Temperature in {farm.location} and the Market Price for {farm.category.name}.
    4. At the very end of your response, output a JSON block (and nothing else after it) like this:
    ```json
    {{"temp": "32°C", "price": "₦500", "action": "Brief advice"}}
    ```
    """

    try:
        response = genai_client.models.generate_content(
            model="gemini-3-pro-preview",
            contents=[
                types.Content(role="user", parts=[types.Part(text=system_instruction)]),
                *gemini_history, 
                types.Content(role="user", parts=current_parts)
            ],
            config=types.GenerateContentConfig(tools=[{"google_search": {}}])
        )
        ai_full_text = response.text
        
        ai_text_display = ai_full_text
        telemetry = {}
        
        if "```json" in ai_full_text:
            try:
                json_part = ai_full_text.split("```json")[1].split("```")[0]
                telemetry = json.loads(json_part)
                ai_text_display = ai_full_text.split("```json")[0]

                # --- NEW: SAVE TO DATABASE SO IT PERSISTS ON REFRESH ---
                if telemetry.get('price') and telemetry['price'] != "N/A":
                    new_log = MarketPriceLogs(
                        category_id=farm.category_id,
                        location=farm.location,
                        price=telemetry['price'],
                        trend="Live Update"
                    )
                    db.session.add(new_log)

                if telemetry.get('action'):
                    # Save as a notification so it updates the ACTION box on the dashboard
                    new_notif = Notifications(
                        farm_id=farm.id,
                        type='care',
                        title="Live Recommendation",
                        message=ai_text_display[:200] + "...",
                        priority='medium',
                        action_recommended=telemetry['action']
                    )
                    db.session.add(new_notif)
                # ------------------------------------------------------

            except Exception as e:
                print(f"Telemetry save error: {e}")

    except Exception as e:
        ai_text_display = "I'm having trouble connecting to the satellite. Please try again."
        telemetry = {}
        print(f"Gemini Error: {e}")

    history.append({
        "sender": "ai", 
        "text": ai_text_display,
        "timestamp": datetime.now().strftime("%I:%M %p")
    })
    
    farm.conversation_history_json = json.dumps(history)
    db.session.commit() # Saves history, price logs, and notifications all at once

    return jsonify({'response': ai_text_display, 'telemetry': telemetry})

@bp.route('/setup_farm/<category_name>/<category_type>', methods=['GET', 'POST'])
def setup_farm_chat(category_name, category_type):
    if 'setup_data' not in session or session['setup_data'].get('category') != category_name:
        prompt = f"""You are setting up a farm for '{category_name}' ({category_type}). 
        Generate a short, welcoming question asking the user if they are starting with specific inputs relevant to {category_name} 
        (e.g., for Chicken: 'Eggs or Day-old Chicks?', for Cassava: 'Stems?', for Goat: 'Kids or Adults?').
        Return ONLY the text of the question."""
        
        try:
            response = genai_client.models.generate_content(
                model="gemini-3-pro-preview", contents=prompt
            )
            initial_q = response.text
        except:
            initial_q = f"How are you starting your {category_name} farm?"

        session['setup_data'] = {
            'category': category_name,
            'type': category_type,
            'step': 1,
            'history': [{'sender': 'ai', 'text': initial_q}]
        }
    
    if request.method == 'POST':
        user_msg = request.json.get('message', '').strip()
        setup = session['setup_data']
        setup['history'].append({'sender': 'user', 'text': user_msg})
        
        prompt = f"""
        Context: Setting up a {setup['category']} ({setup['type']}) farm.
        Current Step: {setup['step']} (1=Method Selection, 2=Start Date).
        User said: "{user_msg}"
        
        Task:
        1. If user is off-topic (e.g., talks about ice cream), be polite, acknowledge it, but gently steer back to the question.
        2. If Step 1: Extract the starting method (e.g., seed, egg, stem, calf).
        3. If Step 2: Extract date formatted YYYY-MM-DD (assume 'today' is {datetime.now().strftime('%Y-%m-%d')}).
        
        Return JSON: {{
            "status": "valid" | "off_topic" | "invalid",
            "reply": "AI response text here",
            "extracted_data": "extracted value or null"
        }}
        """

        try:
            response = genai_client.models.generate_content(
                model="gemini-3-pro-preview",
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            result = json.loads(response.text)
        except:
            result = {"status": "off_topic", "reply": "Could you please repeat that?"}

        setup['history'].append({'sender': 'ai', 'text': result.get('reply', '...')})

        if result.get('status') == 'valid':
            if setup['step'] == 1:
                setup['method'] = result.get('extracted_data', 'seed')
                setup['step'] = 2
                if "?" not in result['reply']:
                     setup['history'].append({'sender': 'ai', 'text': "Great. When did you start this farm? (e.g., Today, or YYYY-MM-DD)"})
            
            elif setup['step'] == 2:
                setup['start_date'] = result.get('extracted_data', datetime.now().strftime('%Y-%m-%d'))
                setup['step'] = 3
                session.modified = True
                return jsonify({'status': 'login_gate', 'history': setup['history']})

        session.modified = True
        return jsonify({'status': 'continue', 'history': setup['history']})

    return render_template('setup_farm.html', category_name=category_name, history=session['setup_data']['history'])

@bp.route('/complete_setup', methods=['POST'])
def complete_setup():
    email = request.form.get('email')
    password = request.form.get('password')
    
    user = User.query.filter_by(email=email).first()
    if not user:
        user = User(
            email=email, 
            password_hash=generate_password_hash(password),
            location="Lagos, Nigeria"
        )
        db.session.add(user)
        db.session.commit()
    else:
        if user.password_hash and not check_password_hash(user.password_hash, password):
            from flask import flash
            flash('Incorrect password for this account.')
            return redirect(url_for('main.index'))
            
    login_user(user)

    if 'setup_data' in session:
        data = session['setup_data']
        cat = GlobalCategories.query.filter_by(name=data['category'], type=data['type']).first()
        if not cat:
            cat = GlobalCategories(name=data['category'], type=data['type'], is_custom=True)
            db.session.add(cat)
            db.session.commit()

        farm = UserFarms(
            user_id=user.id,
            category_id=cat.id,
            start_method=data.get('method', 'seed'),
            start_date=datetime.strptime(data.get('start_date'), '%Y-%m-%d'),
            current_stage='Planting/Initial',
            location=user.location,
            conversation_history_json=json.dumps(data.get('history', [])),
            breadcrumb_json=json.dumps(["Home", data['type'], data['category']])
        )
        db.session.add(farm)
        db.session.commit()

        welcome_msg = f"Your autonomous monitoring for {farm.category.name} is now ACTIVE. I am scanning weather and market prices in {farm.location}."
        notification = Notifications(
            farm_id=farm.id,
            type='care',
            title="✨ Autonomous Mode Activated",
            message=welcome_msg,
            priority='high',
            action_recommended="Check your dashboard for the first 4-day action plan."
        )
        db.session.add(notification)
        db.session.commit()

        send_notification_email(farm, notification)
        
        autonomous_weather_check.apply_async(args=[farm.id], countdown=5)
        autonomous_price_check.apply_async(args=[farm.id], countdown=10)
        
        session.pop('setup_data', None)
        return redirect(url_for('farm.farm_detail', farm_token=farm.share_token))
        
    return redirect(url_for('main.dashboard'))