import re
from typing import Any

# Regex patterns for sensitive data
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b')
CREDIT_CARD_REGEX = re.compile(r'\b(?:\d[ -]*?){13,16}\b')
BEARER_TOKEN_REGEX = re.compile(r'Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*', re.IGNORECASE)
JWT_REGEX = re.compile(r'\beyJ[A-Za-z0-9-_]+\.eyJ[A-Za-z0-9-_]+\.[A-Za-z0-9-_]+\b')
API_KEY_REGEX = re.compile(r'(?:api[_-]?key|secret|token|password|auth)[\'\":\s=]+([A-Za-z0-9_\-\.]{12,})', re.IGNORECASE)

SENSITIVE_KEY_NAMES = {
    'password', 'secret', 'token', 'authorization', 'auth_token', 
    'access_token', 'refresh_token', 'api_key', 'apikey', 'private_key',
    'ssn', 'credit_card', 'cvv', 'cvc'
}

def redact_string(val: str) -> str:
    if not isinstance(val, str):
        return val
    s = val
    s = BEARER_TOKEN_REGEX.sub("Bearer [REDACTED_TOKEN]", s)
    s = JWT_REGEX.sub("[REDACTED_JWT]", s)
    s = CREDIT_CARD_REGEX.sub("[REDACTED_CARD]", s)
    s = EMAIL_REGEX.sub("[REDACTED_EMAIL]", s)
    return s

def redact_sensitive_data(obj: Any) -> Any:
    """Recursively traverses objects, dictionaries, and lists to redact secrets and sensitive data."""
    if isinstance(obj, dict):
        redacted = {}
        for k, v in obj.items():
            if str(k).lower() in SENSITIVE_KEY_NAMES:
                redacted[k] = "[REDACTED_SENSITIVE_FIELD]"
            else:
                redacted[k] = redact_sensitive_data(v)
        return redacted
    elif isinstance(obj, list):
        return [redact_sensitive_data(item) for item in obj]
    elif isinstance(obj, str):
        return redact_string(obj)
    return obj
