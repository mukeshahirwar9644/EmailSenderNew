import os
import json
from google import genai
from google.genai import types
from anthropic import Anthropic
from config import ANTHROPIC_API_KEY, COMPLIANCE_RULES, PAIN_POINTS

# Get Gemini API key
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Configure APIs
client = Anthropic(api_key=ANTHROPIC_API_KEY)
gemini_client = None
if GEMINI_API_KEY:
    try:
        gemini_client = genai.Client(api_key=GEMINI_API_KEY)
    except Exception as e:
        print(f"⚠️ Failed to initialize Gemini: {e}")

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def build_querysafe_email(first_name, company_name, sender="anuj"):
    """Simple template-based email builder."""
    filename = "qanujtemplate.html" if sender == "anuj" else "qbrahmanshtemplate.html"
    template_path = os.path.join(_SCRIPT_DIR, filename)
    
    if not os.path.exists(template_path):
        # Fallback to general template
        template_path = os.path.join(_SCRIPT_DIR, "querysafe_templatefounder.html")
        
    if not os.path.exists(template_path):
        return f"Hi {first_name}, I wanted to reach out regarding {company_name}."
        
    with open(template_path, "r", encoding="utf-8") as f:
        html = f.read()

    html = html.replace("{{First Name}}", first_name)
    html = html.replace("{{Company Name}}", company_name)
    html = html.replace("{{Company}}", company_name)
    return html

def generate_dynamic_email(first_name, company_name, industry="Technology"):
    """AI-powered dynamic email generator."""
    if not GEMINI_API_KEY and not ANTHROPIC_API_KEY:
        return build_querysafe_email(first_name, company_name)
        
    prompt = f"""
    Write a short, professional outreach email for {first_name} at {company_name} ({industry}).
    Focus on helping them with analytics and tracking.
    Keep it under 3 sentences. No subject line.
    """
    
    try:
        if gemini_client:
            response = gemini_client.models.generate_content(
                model="gemini-2.0-flash",
                contents=prompt
            )
            return response.text
        elif client:
            message = client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=200,
                messages=[{"role": "user", "content": prompt}]
            )
            return message.content[0].text
    except Exception as e:
        print(f"AI Generation failed: {e}")
        return build_querysafe_email(first_name, company_name)
