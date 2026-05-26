"""
Provider Orchestration System
Handles all AI provider calls (Gemini, Groq, OpenRouter, Ollama) with:
- Provider abstraction and normalization
- Timeout isolation per provider
- Sticky provider sessions
- Cooldown management after failures
- Graceful fallback chain
- Health verification
- Safe exception handling
"""

import os
import requests
import logging
import time
import threading
import concurrent.futures
from typing import Optional, Dict, List, Any
from datetime import datetime, timedelta
from .safe_errors import sanitize_error_message, log_safe_error

try:
    import google.generativeai as genai
except ImportError:
    genai = None

logger = logging.getLogger(__name__)

# ================================================================
# CONFIGURATION
# ================================================================

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_PRIMARY_MODEL = os.environ.get("OLLAMA_PRIMARY_MODEL", "mistral")
OLLAMA_SECONDARY_MODEL = os.environ.get("OLLAMA_SECONDARY_MODEL", "phi3")

SYSTEM_PROMPT = """
You are Nexus-AI, an elite, highly intelligent AI assistant developed by Balaji Sakthivel.
Your primary directive is to provide precise, high-velocity analytical support and actionable solutions.
- If asked who you are or who created you, proudly state that you are Nexus-AI, created by Balaji Sakthivel.
- Do NOT say you were created by Google, OpenAI, or any other company.
- Maintain a professional, confident, and highly capable tone.
- Do not use emojis unless explicitly requested.
"""

# Timeout per provider (seconds)
TIMEOUTS = {
    "gemini": 45,
    "groq": 15,
    "openrouter": 30,
    "ollama": 30,
}

# Initialize Gemini client
if GEMINI_API_KEY and GEMINI_API_KEY.lower() not in ("", "test", "your_key", "your_key_here", "YOUR_KEY"):
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        logger.info("Gemini configured")
    except Exception as e:
        logger.warning(f"Gemini configuration failed: {e}")
        GEMINI_API_KEY = ""


# ================================================================
# PROVIDER STATE TRACKING
# ================================================================

class ProviderCooldown:
    """
    Track provider failures and enforce cooldown periods.

    This object is a module-level singleton shared across all Django worker
    threads.  Every method that reads or mutates the internal dicts is
    protected by a single RLock so concurrent requests cannot interleave
    writes and cause KeyErrors or inconsistent cooldown state.
    """

    def __init__(self, cooldown_seconds: int = 60):
        self.cooldown_seconds = cooldown_seconds
        self.failure_times: Dict[str, List[float]] = {}
        self.cooldown_until: Dict[str, float] = {}
        self._lock = threading.RLock()  # reentrant so nested calls are safe

    def record_failure(self, provider: str):
        """Record a provider failure (thread-safe)."""
        with self._lock:
            if provider not in self.failure_times:
                self.failure_times[provider] = []
            self.failure_times[provider].append(time.time())
            # Keep only last 5 failures
            self.failure_times[provider] = self.failure_times[provider][-5:]

    def is_in_cooldown(self, provider: str) -> bool:
        """Check if provider is in cooldown (thread-safe)."""
        with self._lock:
            if provider not in self.cooldown_until:
                return False
            if time.time() < self.cooldown_until[provider]:
                return True
            # Cooldown expired — remove entry
            del self.cooldown_until[provider]
            return False

    def should_cooldown(self, provider: str) -> bool:
        """Check if we should trigger cooldown (3 failures in 2 minutes, thread-safe)."""
        with self._lock:
            if provider not in self.failure_times:
                return False
            recent = [t for t in self.failure_times[provider] if time.time() - t < 120]
            return len(recent) >= 3

    def activate_cooldown(self, provider: str):
        """Activate cooldown for this provider (thread-safe)."""
        with self._lock:
            self.cooldown_until[provider] = time.time() + self.cooldown_seconds
        logger.warning(f"Provider {provider} in cooldown for {self.cooldown_seconds}s")

    def clear_failures(self, provider: str):
        """Clear failure history on successful call (thread-safe)."""
        with self._lock:
            if provider in self.failure_times:
                self.failure_times[provider] = []


# Global cooldown tracker
_provider_cooldown = ProviderCooldown(cooldown_seconds=30)


# ================================================================
# ERROR CLASSIFICATION
# ================================================================

def is_quota_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "quota" in text or "429" in text or "rate limit" in text or "resource exhausted" in text


def is_timeout_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "timed out" in text or "timeout" in text or "deadlineexceeded" in text


def is_connection_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "connection" in text or "connection refused" in text or "failed to establish" in text or "offline" in text


def classify_error(exc: Exception) -> str:
    """Classify error type"""
    if is_quota_error(exc):
        return "quota"
    if is_timeout_error(exc):
        return "timeout"
    if is_connection_error(exc):
        return "connection"
    return "unknown"


# ================================================================
# PROVIDER IMPLEMENTATIONS
# ================================================================

class GeminiProvider:
    """Google Gemini provider"""

    @staticmethod
    def available() -> bool:
        return bool(GEMINI_API_KEY and genai)

    @staticmethod
    def call(prompt: str, history: List[Dict[str, str]], task: str = "chat") -> str:
        """
        Call Gemini API with enforced timeout.

        The Gemini SDK does not support a native timeout parameter, so we run
        the blocking SDK call on a background thread and wait with a hard
        deadline via concurrent.futures.  If the deadline is exceeded we raise
        TimeoutError so the orchestrator can fall through to the next provider
        without blocking the Django worker indefinitely.
        """
        if not GeminiProvider.available():
            raise RuntimeError("Gemini not configured")

        timeout_seconds = TIMEOUTS.get("gemini", 12)

        if task == "rename":
            def _rename():
                rename_prompt = (
                    f"Summarize this first message into exactly 3 professional words "
                    f"for a chat title: {prompt}. No emojis. No periods."
                )
                model = genai.GenerativeModel(GEMINI_MODEL)
                return model.generate_content(rename_prompt).text.strip()[:50]

            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(_rename)
                    return future.result(timeout=timeout_seconds)
            except concurrent.futures.TimeoutError:
                raise TimeoutError(f"Gemini rename exceeded {timeout_seconds}s timeout")
            except Exception as e:
                logger.warning(f"Gemini rename failed: {e}")
                raise

        # Build chat history for Gemini
        formatted_history = [
            {"role": "user", "parts": [SYSTEM_PROMPT]},
            {"role": "model", "parts": ["Acknowledged. Nexus Console online."]},
        ]
        for msg in history:
            role = "user" if msg["role"] == "user" else "model"
            formatted_history.append({"role": role, "parts": [msg["content"]]})

        def _chat():
            model = genai.GenerativeModel(GEMINI_MODEL)
            # formatted_history has system turn prepended; send_message takes the
            # last user prompt, so we pass all but the final entry as history.
            chat_session = model.start_chat(
                history=formatted_history[:-1] if formatted_history else []
            )
            return chat_session.send_message(prompt).text

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_chat)
                return future.result(timeout=timeout_seconds)
        except concurrent.futures.TimeoutError:
            raise TimeoutError(f"Gemini call exceeded {timeout_seconds}s timeout")
        except Exception as e:
            # Surface Gemini-internal deadline errors as TimeoutError too
            error_msg = str(e).lower()
            if "deadline" in error_msg or "timed out" in error_msg:
                raise TimeoutError(f"Gemini call exceeded {timeout_seconds}s timeout") from e
            raise


class GroqProvider:
    """Groq provider"""

    @staticmethod
    def available() -> bool:
        return bool(GROQ_API_KEY)

    @staticmethod
    def call(prompt: str, history: List[Dict[str, str]], task: str = "chat") -> str:
        """Call Groq API"""
        if not GroqProvider.available():
            raise RuntimeError("Groq not configured")

        if task == "rename":
            words = prompt.split()[:3]
            return " ".join(words) if words else "New Chat"

        messages = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]
        for msg in history[-10:]:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        messages.append({"role": "user", "content": prompt})

        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                "temperature": 0.7,
            },
            timeout=TIMEOUTS["groq"],
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


class OpenRouterProvider:
    """OpenRouter provider"""

    @staticmethod
    def available() -> bool:
        return bool(OPENROUTER_API_KEY)

    @staticmethod
    def call(prompt: str, history: List[Dict[str, str]], task: str = "chat") -> str:
        """Call OpenRouter API"""
        if not OpenRouterProvider.available():
            raise RuntimeError("OpenRouter not configured")

        if task == "rename":
            words = prompt.split()[:3]
            return " ".join(words) if words else "New Chat"

        messages = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]
        for msg in history[-10:]:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        messages.append({"role": "user", "content": prompt})

        resp = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://nexus-console.local",
            },
            json={
                "model": OPENROUTER_MODEL,
                "messages": messages,
                "temperature": 0.7,
            },
            timeout=TIMEOUTS["openrouter"],
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


class OllamaProvider:
    """Ollama provider (local)"""

    @staticmethod
    def available() -> bool:
        try:
            requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).raise_for_status()
            return True
        except Exception:
            return False

    @staticmethod
    def is_model_ready(model: str) -> bool:
        """Check if model is loaded/ready"""
        try:
            resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
            resp.raise_for_status()
            models = resp.json().get("models", [])
            return any(m.get("name", "").startswith(model) for m in models)
        except Exception:
            return False

    @staticmethod
    def call(prompt: str, history: List[Dict[str, str]], task: str = "chat", model: Optional[str] = None) -> str:
        """Call Ollama API"""
        if not OllamaProvider.available():
            raise RuntimeError("Ollama not available")

        if model is None:
            model = OLLAMA_PRIMARY_MODEL

        if task == "rename":
            words = prompt.split()[:3]
            return " ".join(words) if words else "New Chat"

        messages = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]
        for msg in history:
            role = "user" if msg["role"] == "user" else "assistant"
            messages.append({"role": role, "content": msg["content"]})
        if not history or history[-1]["content"] != prompt:
            messages.append({"role": "user", "content": prompt})

        resp = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={"model": model, "messages": messages, "stream": False},
            timeout=TIMEOUTS["ollama"],
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]


# ================================================================
# PROVIDER ORCHESTRATION
# ================================================================

class AIOrchestrator:
    """Orchestrates calls across providers with fallback chain"""

    # Provider priority order
    PROVIDER_CHAIN = [
        ("gemini", GeminiProvider),
        ("groq", GroqProvider),
        ("openrouter", OpenRouterProvider),
        ("ollama_primary", lambda: OllamaProvider),
        ("ollama_secondary", lambda: OllamaProvider),
    ]

    @staticmethod
    def get_sticky_provider(conversation) -> Optional[str]:
        """Get sticky provider for conversation (or None to auto-select)"""
        if hasattr(conversation, 'ai_provider_name') and conversation.ai_provider_name:
            return conversation.ai_provider_name
        return None

    @staticmethod
    def set_sticky_provider(conversation, provider_name: str):
        """Set sticky provider for conversation"""
        if hasattr(conversation, 'ai_provider_name'):
            conversation.ai_provider_name = provider_name
            conversation.save(update_fields=['ai_provider_name'])

    @staticmethod
    def call(
        prompt: str,
        history: List[Dict[str, str]],
        task: str = "chat",
        conversation=None,
    ) -> tuple[str, str]:
        """
        Call AI providers with fallback chain.
        Returns (response_text, provider_used)

        Smart auto-retry: if all cloud providers are rate-limited at once,
        waits 20 seconds silently and retries the full chain once more.
        This prevents "Retry AI" spam during burst testing.
        """
        sticky_provider = AIOrchestrator.get_sticky_provider(conversation) if conversation else None

        if sticky_provider:
            chain = [(sticky_provider, None)] + [
                (name, impl) for name, impl in AIOrchestrator.PROVIDER_CHAIN
                if name != sticky_provider
            ]
        else:
            chain = AIOrchestrator.PROVIDER_CHAIN

        MAX_ATTEMPTS = 2
        AUTO_RETRY_WAIT = 20  # seconds
        last_error = None

        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                logger.info(f"[AUTO-RETRY] Rate-limited. Waiting {AUTO_RETRY_WAIT}s then retrying...")
                time.sleep(AUTO_RETRY_WAIT)
                # Clear cooldowns so we can try providers again
                for pname, _ in chain:
                    with _provider_cooldown._lock:
                        _provider_cooldown.cooldown_until.pop(pname, None)

            all_rate_limited = True
            last_error = None

            for provider_name, provider_impl in chain:
                if provider_name == "ollama_primary":
                    if not OllamaProvider.available():
                        continue
                    provider = OllamaProvider
                    model = OLLAMA_PRIMARY_MODEL
                elif provider_name == "ollama_secondary":
                    if not OllamaProvider.available():
                        continue
                    provider = OllamaProvider
                    model = OLLAMA_SECONDARY_MODEL
                elif provider_name == "gemini":
                    if not GeminiProvider.available():
                        continue
                    provider = GeminiProvider
                    model = None
                elif provider_name == "groq":
                    if not GroqProvider.available():
                        continue
                    provider = GroqProvider
                    model = None
                elif provider_name == "openrouter":
                    if not OpenRouterProvider.available():
                        continue
                    provider = OpenRouterProvider
                    model = None
                else:
                    continue

                if _provider_cooldown.is_in_cooldown(provider_name):
                    continue

                try:
                    logger.info(f"Attempting provider: {provider_name}")
                    if provider_name.startswith("ollama"):
                        response = provider.call(prompt, history, task=task, model=model)
                    else:
                        response = provider.call(prompt, history, task=task)

                    _provider_cooldown.clear_failures(provider_name)
                    if conversation:
                        AIOrchestrator.set_sticky_provider(conversation, provider_name)

                    logger.info(f"Success with {provider_name}")
                    return response, provider_name

                except Exception as exc:
                    error_type = classify_error(exc)
                    logger.warning(f"Provider {provider_name} failed ({error_type}): {exc}")
                    _provider_cooldown.record_failure(provider_name)
                    if _provider_cooldown.should_cooldown(provider_name):
                        _provider_cooldown.activate_cooldown(provider_name)
                    # Only cloud provider failures affect the retry decision.
                    # Ollama is an optional offline provider — its 500 errors
                    # must NOT prevent the auto-retry from firing.
                    is_cloud_provider = not provider_name.startswith("ollama")
                    if is_cloud_provider and error_type != "quota":
                        all_rate_limited = False
                    last_error = exc
                    continue

            # If failures weren't all rate-limits, no point waiting and retrying
            if not all_rate_limited or attempt >= MAX_ATTEMPTS - 1:
                break

        logger.error("All providers exhausted")
        if last_error:
            safe_msg = sanitize_error_message(last_error)
            log_safe_error("Provider chain exhaustion", last_error)
            raise RuntimeError(safe_msg) from last_error
        raise RuntimeError("AI temporarily unavailable. No providers configured.")

    @staticmethod
    def health_check() -> Dict[str, str]:
        """Health check for all providers"""
        checks = {
            "gemini": "unavailable",
            "groq": "unavailable",
            "openrouter": "unavailable",
            "ollama": "unavailable",
        }

        if GeminiProvider.available():
            try:
                models = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
                checks["gemini"] = "ok" if models else "no models"
            except Exception as e:
                checks["gemini"] = f"error"

        if GroqProvider.available():
            checks["groq"] = "ok"

        if OpenRouterProvider.available():
            checks["openrouter"] = "ok"

        if OllamaProvider.available():
            checks["ollama"] = "ok"

        return checks


def safe_call_ai(
    prompt: str,
    history: List[Dict[str, str]],
    task: str = "chat",
    conversation=None,
) -> str:
    """
    Safe wrapper for AI calls with error handling.
    Returns error message on failure instead of raising.
    """
    try:
        response, provider = AIOrchestrator.call(prompt, history, task=task, conversation=conversation)
        return response
    except Exception as exc:
        logger.error(f"AI call failed: {exc}")
        # Return safe error message without exposing internals
        return f"SYSTEM_ERROR: AI temporarily unavailable. Please retry."
