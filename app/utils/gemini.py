# app/utils/gemini.py
import json
from google import genai
from google.genai import types
from config import Config

genai_client = genai.Client(api_key=Config.GEMINI_API_KEY)

def identify_plant_animal_from_image(image_data, category_type):
    try:
        response = genai_client.models.generate_content(
            model="gemini-3-flash-preview",
            contents=[
                types.Content(
                    parts=[
                        types.Part(text=f"Identify this {'plant' if category_type == 'plant' else 'animal'}. Provide the common name and scientific name. Return as JSON: {{\"name\": \"...\", \"scientific_name\": \"...\"}}"),
                        types.Part(
                            inline_data=types.Blob(
                                mime_type="image/jpeg",
                                data=image_data
                            ),
                            media_resolution={"level": "media_resolution_high"}
                        )
                    ]
                )
            ],
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_level="minimal"),
                response_mime_type="application/json"
            )
        )
        
        result = json.loads(response.text)
        return result.get('name'), result.get('scientific_name')
    except Exception as e:
        print(f"Error identifying image: {e}")
        return None, None

def generate_professional_image(description, category_name, category_type):
    try:
        prompt = f"Generate a professional 4K catalog image of {description} ({category_name}) suitable for an agricultural database. The image should be clear, well-lit, and showcase the {'plant' if category_type == 'plant' else 'animal'} in its best form."
        
        response = genai_client.models.generate_content(
            model="gemini-3-pro-image-preview",
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[{"google_search": {}}],
                image_config=types.ImageConfig(
                    aspect_ratio="1:1",
                    image_size="4K"
                )
            )
        )
        
        image_parts = [part for part in response.candidates[0].content.parts if hasattr(part, 'inline_data') and part.inline_data]
        
        if image_parts:
            image_data = image_parts[0].inline_data.data
            thought_sig = None
            
            for part in response.candidates[0].content.parts:
                if hasattr(part, 'thought_signature') and part.thought_signature:
                    thought_sig = part.thought_signature
                    break
            
            return image_data, thought_sig
        
        return None, None
    except Exception as e:
        print(f"Error generating image: {e}")
        return None, None

def research_growth_cycle(category_name, scientific_name, category_type):
    try:
        prompt = f"""Research the complete growth cycle and farming requirements for {category_name} ({scientific_name}).

Provide detailed information in JSON format:
{{
  "germination_days": number (for plants) or "incubation_days": number (for animals),
  "growth_stages": [
    {{"name": "stage name", "days": "day range", "care_tips": "tips"}},
    ...
  ],
  "total_days_to_maturity": number,
  "watering_schedule": "description" (for plants) or "feeding_schedule": "description" (for animals),
  "common_issues": ["issue1", "issue2"],
  "harvest_indicators": ["indicator1", "indicator2"] or "market_ready_indicators": ["indicator1"],
  "market_category": "category"
}}

Use Google Search to find accurate, current information."""

        response = genai_client.models.generate_content(
            model="gemini-3-pro-preview",
            contents=prompt,
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_level="high"),
                tools=[{"google_search": {}}, {"url_context": {}}],
                response_mime_type="application/json"
            )
        )
        
        data = json.loads(response.text)
        
        thought_sig = None
        for part in response.candidates[0].content.parts:
            if hasattr(part, 'thought_signature') and part.thought_signature:
                thought_sig = part.thought_signature
                break
        
        return data, thought_sig
    except Exception as e:
        print(f"Error researching growth cycle: {e}")
        return None, None
def chat_with_farm_ai(farm_name, location, history, message, image_bytes=None, mime_type=None):
    """
    Modular version of the chat logic. 
    Handles only the AI interaction to keep it clean.
    """
    system_instruction = f"""
    You are the Farm Assistant. 
    1. Answer the user's question helpfully regarding {farm_name} in {location}.
    2. Analyze any images provided.
    3. ALWAYS use Google Search to find the CURRENT Temperature in {location} and the Market Price for {farm_name}.
    4. At the very end of your response, output a JSON block like this:
    ```json
    {{"temp": "32°C", "price": "₦500", "action": "Brief advice"}}
    ```
    """

    gemini_history = []
    for h in history:
        role = "user" if h['sender'] == 'user' else "model"
        gemini_history.append(types.Content(role=role, parts=[types.Part(text=h.get('text', ''))]))

    current_parts = [types.Part(text=message)]
    if image_bytes:
        current_parts.append(types.Part(inline_data=types.Blob(mime_type=mime_type, data=image_bytes)))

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
        return response.text
    except Exception as e:
        print(f"Gemini Error: {e}")
        return "I'm having trouble connecting to the satellite. ```json\n{}\n```"