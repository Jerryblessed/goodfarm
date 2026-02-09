# app/routes/api.py
from flask import Blueprint, request, jsonify, Response, stream_with_context, send_file
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
import os
import requests
from app import db
from app.models import GlobalCategories, UserFarms
from app.utils.drive import search_drive_for_category, get_available_categories_from_drive, proxy_drive_stream
from app.utils.gemini import identify_plant_animal_from_image
from config import Config

bp = Blueprint('api', __name__, url_prefix='/api')

@bp.route('/inventory', methods=['POST'])
def get_inventory():
    data = request.json
    category_type = data.get('type')
    
    available = get_available_categories_from_drive(category_type)
    
    return jsonify({'inventory': available})

@bp.route('/category_image/<name>/<type>')
def get_category_image(name, type):
    result = search_drive_for_category(name, type)
    
    if result is None:
        return jsonify({"error": "Image not found"}), 404
    
    drive_id, filename = result
    
    response = proxy_drive_stream(drive_id)
    
    if response is None:
        return jsonify({"error": "Failed to download image from Drive"}), 404
        
    return response

@bp.route('/category_image_by_id/<int:category_id>')
def get_category_image_by_id(category_id):
    category = GlobalCategories.query.get_or_404(category_id)
    
    if not category.drive_image_filename:
        return Response(status=404)
    
    result = search_drive_for_category(category.name, category.type)
    
    if not result:
        return Response(status=404)
    
    drive_id, _ = result
    
    google_url = f"https://www.googleapis.com/drive/v3/files/{drive_id}?alt=media&key={Config.PUBLIC_API_KEY}"
    req = requests.get(google_url, stream=True)
    
    if req.status_code != 200:
        return Response(status=404)
    
    def generate():
        for chunk in req.iter_content(chunk_size=8192):
            if chunk:
                yield chunk
    
    return Response(stream_with_context(generate()), mimetype='image/png')

@bp.route('/identify_upload', methods=['POST'])
def identify_upload():
    image = request.files.get('image')
    category_type = request.form.get('type')
    
    if not image:
        return jsonify({'error': 'No image provided'}), 400
    
    image_data = image.read()
    
    name, scientific_name = identify_plant_animal_from_image(image_data, category_type)
    
    if not name:
        return jsonify({'error': 'Could not identify image'}), 400
    
    category = GlobalCategories.query.filter_by(name=name, type=category_type).first()
    
    if category:
        return jsonify({'exists': True, 'name': name, 'category_id': category.id})
    else:
        return jsonify({
            'exists': False,
            'name': name,
            'scientific_name': scientific_name
        })

@bp.route('/farm/<string:farm_token>/toggle_email', methods=['POST'])
@login_required
def toggle_email(farm_token):
    farm = UserFarms.query.filter_by(share_token=farm_token).first_or_404()
    if farm.user_id != current_user.id:
        return jsonify(error="Forbidden"), 403
    
    data = request.json
    farm.email_updates_enabled = data.get('enabled', True)
    db.session.commit()
    return jsonify(success=True)

@bp.route('/farm/<string:farm_token>/delete_msg', methods=['POST'])
@login_required
def delete_message(farm_token):
    import json
    farm = UserFarms.query.filter_by(share_token=farm_token).first_or_404()
    data = request.json
    index = data.get('index')
    
    history = json.loads(farm.conversation_history_json)
    
    if 0 <= index < len(history):
        history.pop(index)
        
        farm.conversation_history_json = json.dumps(history)
        db.session.commit()
        return jsonify({'success': True})
        
    return jsonify({'error': 'Invalid index'}), 400

@bp.route('/farm/<string:farm_token>/telemetry')
@login_required
def get_telemetry_endpoint(farm_token):
    from app.models import MarketPriceLogs, Notifications
    farm = UserFarms.query.filter_by(share_token=farm_token).first_or_404()
    
    latest_price = MarketPriceLogs.query.filter_by(category_id=farm.category_id)\
        .order_by(MarketPriceLogs.checked_at.desc()).first()
    price_val = latest_price.price if latest_price else "Pending..."

    latest_notif = Notifications.query.filter_by(farm_id=farm.id)\
        .order_by(Notifications.created_at.desc()).first()
    action_val = latest_notif.action_recommended if latest_notif else "Check alerts for details."

    temp_val = "--" 
    if latest_notif and latest_notif.type == 'weather':
        temp_val = "See Alerts"

    return jsonify({
        "temp": temp_val,
        "price": price_val,
        "suggested_action": action_val
    })

@bp.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_file(os.path.join(Config.UPLOAD_FOLDER, filename))