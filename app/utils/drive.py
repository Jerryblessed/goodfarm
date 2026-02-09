# app/utils/drive.py
import os
import httplib2
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google_auth_httplib2 import AuthorizedHttp
from flask import Response, redirect
import requests
import cachetools
from config import Config

image_cache = cachetools.TTLCache(maxsize=100, ttl=3600)

def get_drive_service():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', Config.SCOPES_DRIVE)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
            with open('token.json', 'w') as token:
                token.write(creds.to_json())
        else:
            return None
    
    http_instance = httplib2.Http(timeout=60)
    authed_http = AuthorizedHttp(creds, http=http_instance)
    
    return build('drive', 'v3', http=authed_http)

def upload_image_to_drive(file_path, filename):
    service = get_drive_service()
    if not service:
        return None, None
    
    file_metadata = {
        'name': filename,
        'parents': [Config.DRIVE_FOLDER_ID]
    }
    
    if filename.endswith('.png'):
        mime_type = 'image/png'
    elif filename.endswith('.jpg') or filename.endswith('.jpeg'):
        mime_type = 'image/jpeg'
    else:
        mime_type = 'image/png'
    
    media = MediaFileUpload(file_path, mimetype=mime_type, resumable=True)
    file = service.files().create(body=file_metadata, media_body=media, fields='id').execute()
    
    service.permissions().create(fileId=file.get('id'), body={'type': 'anyone', 'role': 'reader'}).execute()
    
    return file.get('id')

def search_drive_for_category(name, cat_type):
    service = get_drive_service()
    if not service:
        return None

    formatted_name = f"{name.replace(' ', '_')}_{cat_type}"
    
    query = f"name contains '{formatted_name}' and trashed = false"
    
    results = service.files().list(q=query, fields="files(id, name)").execute()
    files = results.get('files', [])
    
    if files:
        return files[0]['id'], files[0]['name']
    return None

def proxy_drive_stream(file_id):
    if file_id in image_cache:
        return Response(image_cache[file_id], mimetype='image/png')

    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', Config.SCOPES_DRIVE)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleRequest())
            with open('token.json', 'w') as token:
                token.write(creds.to_json())
        else:
            return None

    google_url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
    headers = {"Authorization": f"Bearer {creds.token}"}
    
    try:
        resp = requests.get(google_url, headers=headers, timeout=15)
        if resp.status_code == 200:
            image_cache[file_id] = resp.content
            return Response(resp.content, mimetype='image/png')
        return redirect("https://placehold.co/400x400?text=Syncing+Cloud...")
    except Exception as e:
        print(f"❌ Drive Error: {e}")
        return redirect("https://placehold.co/400x400?text=Cloud+Timeout")

def get_available_categories_from_drive(cat_type):
    service = get_drive_service()
    if not service:
        return []

    query = f"name contains '_{cat_type}' and '{Config.DRIVE_FOLDER_ID}' in parents and trashed = false"
    
    try:
        results = service.files().list(q=query, fields="files(id, name)").execute()
        files = results.get('files', [])
    except Exception as e:
        return []

    categories = []
    seen_names = set()

    for file in files:
        if '_' not in file['name']:
            continue
            
        try:
            name_part = file['name'].rsplit('_', 1)[0].replace('_', ' ')
            
            if name_part not in seen_names:
                categories.append({
                    "name": name_part,
                    "drive_id": file['id']
                })
                seen_names.add(name_part)
        except Exception as e:
            continue
            
    return categories