import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# =============================================================================
# API KEYS
# =============================================================================
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# =============================================================================
# PROCESSING LIMITS
# =============================================================================
MAX_DAILY_EMAILS = int(os.getenv("MAX_DAILY_EMAILS", "70"))

# =============================================================================
# EMAIL CONFIGURATION
# =============================================================================
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '465'))
EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', 'True').lower() == 'true'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER)
FROM_NAME = os.getenv('FROM_NAME', 'Outreach Pro')

# =============================================================================
# COMPLIANCE & PAIN POINTS (Used for AI generation)
# =============================================================================
COMPLIANCE_RULES = {
    "India": {
        "default": {"law": "DPDP Act 2023", "hook": "India's new DPDP Act requires consent management."}
    },
    "United States": {
        "default": "state privacy laws"
    },
    "EU": {
        "default": {"law": "GDPR", "hook": "GDPR compliance is critical for third-party tools."}
    }
}

PAIN_POINTS = {
    "analytics_high": {"pain": "Tracking broken?", "pitch": "Server-side tracking fixes this"},
}

def get_email_config():
    """Return email configuration as dict"""
    return {
        'host': EMAIL_HOST,
        'port': EMAIL_PORT,
        'use_ssl': EMAIL_USE_SSL,
        'username': EMAIL_HOST_USER,
        'password': EMAIL_HOST_PASSWORD,
        'from_email': DEFAULT_FROM_EMAIL,
        'from_name': FROM_NAME,
    }