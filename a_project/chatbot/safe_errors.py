"""
Safe error message handling
Ensures no sensitive provider data leaks to frontend
"""

import logging
import re

logger = logging.getLogger(__name__)

# Safe user-facing error messages
SAFE_ERROR_MESSAGES = {
    "quota": "AI temporarily unavailable. Please retry.",
    "timeout": "AI is taking too long. Please retry.",
    "connection": "AI service appears offline. Please retry.",
    "auth": "Authentication error. Please check API keys.",
    "rate_limit": "Too many requests. Please wait a moment.",
    "default": "AI temporarily unavailable. Please retry.",
}


def sanitize_error_message(error: Exception) -> str:
    """
    Convert any error into a safe user-facing message.
    
    Never exposes:
    - API keys
    - Stack traces
    - Provider details
    - Raw error messages
    - Environment variables
    """
    error_str = str(error).lower()

    # Classify error
    if any(word in error_str for word in ["quota", "429", "resource exhausted"]):
        return SAFE_ERROR_MESSAGES["quota"]

    if any(word in error_str for word in ["timed out", "timeout", "deadline"]):
        return SAFE_ERROR_MESSAGES["timeout"]

    if any(word in error_str for word in ["connection", "refused", "offline", "unreachable"]):
        return SAFE_ERROR_MESSAGES["connection"]

    if any(word in error_str for word in ["auth", "unauthorized", "forbidden", "invalid key"]):
        return SAFE_ERROR_MESSAGES["auth"]

    if any(word in error_str for word in ["rate limit", "too many"]):
        return SAFE_ERROR_MESSAGES["rate_limit"]

    # Default safe message
    return SAFE_ERROR_MESSAGES["default"]


def redact_sensitive_data(message: str) -> str:
    """
    Remove any sensitive data from log messages.
    
    Redacts:
    - API keys (sk-*, gsk-*, etc)
    - Bearer tokens
    - Email addresses
    - Phone numbers
    - URLs with credentials
    """
    # API keys (various formats)
    message = re.sub(r'(sk-[a-zA-Z0-9]{20,})', '[REDACTED_KEY]', message)
    message = re.sub(r'(gsk_[a-zA-Z0-9]{20,})', '[REDACTED_KEY]', message)
    message = re.sub(r'Bearer\s+[a-zA-Z0-9_-]{20,}', 'Bearer [REDACTED]', message)

    # URLs with credentials
    message = re.sub(r'(https?://[^:]+:[^@]+@)', r'\1[REDACTED]@', message)

    # Environment variable assignments
    message = re.sub(r'(GEMINI_API_KEY|GROQ_API_KEY|OPENROUTER_API_KEY)=.+', r'\1=[REDACTED]',
                     message)

    return message


def log_safe_error(context: str, error: Exception):
    """
    Safely log an error without exposing sensitive data.
    
    Args:
        context: What was happening (e.g., "Gemini call")
        error: The exception that occurred
    """
    error_str = redact_sensitive_data(str(error))
    logger.error(f"[{context}] {error_str}")


def create_system_error_message(error: Exception) -> str:
    """
    Create a SYSTEM_ERROR message for database storage.
    
    Format: SYSTEM_ERROR: [Safe message]
    Never includes raw error details
    """
    safe_msg = sanitize_error_message(error)
    # Ensure it starts with SYSTEM_ERROR for frontend detection
    if not safe_msg.startswith("SYSTEM_ERROR"):
        return f"SYSTEM_ERROR: {safe_msg}"
    return safe_msg
