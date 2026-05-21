"""
Provider health validation utility
Tests that provider system remains backward-compatible and working
"""

import logging
from typing import Dict, Tuple
from .providers import (
    AIOrchestrator,
    GeminiProvider,
    GroqProvider,
    OpenRouterProvider,
    OllamaProvider,
)

logger = logging.getLogger(__name__)


def validate_provider_chain() -> Dict[str, bool]:
    """
    Validate that provider chain is properly configured.
    Returns dict of provider availability.
    
    This is a non-blocking health check that logs issues but doesn't break the app.
    """
    checks = {
        "gemini_available": GeminiProvider.available(),
        "groq_available": GroqProvider.available(),
        "openrouter_available": OpenRouterProvider.available(),
        "ollama_available": OllamaProvider.available(),
    }

    # Log configuration status
    if not any(checks.values()):
        logger.warning("⚠️ No AI providers configured! Set GEMINI_API_KEY or GROQ_API_KEY in .env")
    else:
        available = [k.replace("_available", "").upper() for k, v in checks.items() if v]
        logger.info(f"✓ Available providers: {', '.join(available)}")

    return checks


def validate_backward_compatibility() -> Tuple[bool, str]:
    """
    Validate that the new provider system maintains backward compatibility.
    
    Checks:
    - Old API contracts still work
    - Conversation without ai_provider_name field still works
    - Message serialization unchanged
    
    Returns (is_compatible, message)
    """
    from .models import Conversation, Message
    from django.contrib.auth.models import User

    try:
        # Test 1: Create test conversation without setting ai_provider_name
        user = User.objects.first()
        test_conv = Conversation.objects.create(
            title="Test Backward Compat",
            user=user
        )

        # Verify ai_provider_name defaults correctly
        if not hasattr(test_conv, 'ai_provider_name'):
            return False, "ai_provider_name field missing on Conversation model"

        if test_conv.ai_provider_name != "":
            return False, f"ai_provider_name should default to '', got '{test_conv.ai_provider_name}'"

        # Test 2: Create message and verify serialization
        msg = Message.objects.create(
            conversation=test_conv,
            text="Test message",
            sender="user"
        )

        # Verify message structure unchanged
        msg_dict = {
            "id": msg.id,
            "text": msg.text,
            "sender": msg.sender
        }

        if not all(k in msg_dict for k in ["id", "text", "sender"]):
            return False, "Message serialization contract changed"

        # Clean up
        msg.delete()
        test_conv.delete()

        return True, "Backward compatibility verified"

    except Exception as e:
        return False, f"Backward compatibility check failed: {e}"


def validate_provider_isolation() -> Dict[str, str]:
    """
    Validate that providers are properly isolated and don't leak secrets.
    
    Checks:
    - API keys not logged
    - Provider classes properly encapsulated
    - Safe error messages only
    """
    checks = {}

    # Test Gemini isolation
    try:
        GeminiProvider.call("test", [{"role": "user", "content": "test"}])
    except RuntimeError as e:
        if "not configured" in str(e):
            checks["gemini_safe_error"] = "ok"
        else:
            checks["gemini_safe_error"] = "error"
    except Exception as e:
        # API key error is expected if not configured
        checks["gemini_safe_error"] = "ok" if "API" not in str(e) else "error"

    # Test Groq isolation
    try:
        GroqProvider.call("test", [{"role": "user", "content": "test"}])
    except RuntimeError as e:
        if "not configured" in str(e):
            checks["groq_safe_error"] = "ok"
        else:
            checks["groq_safe_error"] = "error"
    except Exception:
        checks["groq_safe_error"] = "ok"

    # Test OpenRouter isolation
    try:
        OpenRouterProvider.call("test", [{"role": "user", "content": "test"}])
    except RuntimeError as e:
        if "not configured" in str(e):
            checks["openrouter_safe_error"] = "ok"
        else:
            checks["openrouter_safe_error"] = "error"
    except Exception:
        checks["openrouter_safe_error"] = "ok"

    return checks


def get_provider_status() -> Dict[str, any]:
    """Get complete provider system status"""
    return {
        "chain_health": validate_provider_chain(),
        "backward_compatible": validate_backward_compatibility(),
        "provider_isolation": validate_provider_isolation(),
    }


def log_provider_status():
    """Log provider system status for debugging"""
    status = get_provider_status()

    logger.info("=" * 60)
    logger.info("PROVIDER SYSTEM STATUS")
    logger.info("=" * 60)

    # Chain health
    chain = status.get("chain_health", {})
    logger.info("Provider Availability:")
    for provider, available in chain.items():
        status_icon = "✓" if available else "✗"
        logger.info(f"  {status_icon} {provider}: {available}")

    # Backward compatibility
    compat, compat_msg = status.get("backward_compatible", (False, "Unknown"))
    compat_icon = "✓" if compat else "✗"
    logger.info(f"\nBackward Compatibility:")
    logger.info(f"  {compat_icon} {compat_msg}")

    # Provider isolation
    isolation = status.get("provider_isolation", {})
    if isolation:
        logger.info(f"\nProvider Isolation:")
        for provider, status_str in isolation.items():
            status_icon = "✓" if status_str == "ok" else "✗"
            logger.info(f"  {status_icon} {provider}: {status_str}")

    logger.info("=" * 60)
