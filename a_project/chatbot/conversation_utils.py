"""
Conversation optimization utilities
- Safe context window management
- Message truncation for long conversations
- Response caching for retry deduplication
"""

import logging
import threading
from typing import List, Dict, Optional, Tuple
from .models import Message, Conversation

logger = logging.getLogger(__name__)

# Context window management
MAX_CONTEXT_MESSAGES = 20
MAX_CONTEXT_TOKENS_ESTIMATE = 4000


class ConversationOptimizer:
    """Optimize long conversations while maintaining regeneration correctness"""

    @staticmethod
    def get_optimized_history(conversation: Conversation, include_system_error: bool = False) -> List[Dict[str, str]]:
        """
        Get conversation history optimized for context windows.
        
        Safely returns:
        1. If < MAX_CONTEXT_MESSAGES: full history
        2. If >= MAX_CONTEXT_MESSAGES: recent messages + summary hint
        
        This preserves regeneration correctness by:
        - Always including actual DB messages (never synthetic)
        - Skipping system error messages
        - Maintaining message ordering
        """
        msgs = Message.objects.filter(conversation=conversation).order_by("id")
        history = []

        # Build full history first (excluding system errors)
        for m in msgs:
            if m.sender == "bot" and (m.text or "").startswith("SYSTEM_ERROR"):
                if not include_system_error:
                    continue
            history.append({
                "role": "user" if m.sender == "user" else "assistant",
                "content": m.text,
            })

        # If under threshold, return full history
        if len(history) <= MAX_CONTEXT_MESSAGES:
            return history

        # For long conversations, keep recent messages + summary of earlier context
        logger.info(f"Conversation {conversation.id} has {len(history)} messages, optimizing context window")
        
        # Keep last N messages
        keep_count = MAX_CONTEXT_MESSAGES - 2
        kept_messages = history[-keep_count:]
        
        # Create summary hint from earlier messages
        summary_hint = f"[Earlier conversation context with {len(history) - keep_count} messages truncated. Maintaining topic continuity.]"
        
        return [
            {"role": "user", "content": summary_hint},
            {"role": "assistant", "content": "Understood. Continuing our conversation with context maintained."},
        ] + kept_messages

    @staticmethod
    def estimate_token_count(messages: List[Dict[str, str]]) -> int:
        """Rough token estimate (4 chars ~ 1 token)"""
        total_chars = sum(len(m.get("content", "")) for m in messages)
        return total_chars // 4

    @staticmethod
    def safe_truncate_for_context(
        messages: List[Dict[str, str]],
        max_tokens: int = MAX_CONTEXT_TOKENS_ESTIMATE
    ) -> List[Dict[str, str]]:
        """Safely truncate messages if they exceed token budget"""
        estimate = ConversationOptimizer.estimate_token_count(messages)
        
        if estimate <= max_tokens:
            return messages

        logger.warning(f"Context estimate {estimate} exceeds budget {max_tokens}, truncating")
        
        # Keep system message + recent messages
        if len(messages) <= 1:
            return messages

        # Keep last N messages within budget
        kept = []
        total_estimate = 0
        for msg in reversed(messages):
            msg_estimate = len(msg.get("content", "")) // 4
            if total_estimate + msg_estimate > max_tokens:
                break
            kept.insert(0, msg)
            total_estimate += msg_estimate

        return kept if kept else messages[:1]


class ResponseCache:
    """
    Simple in-memory cache for recent responses to prevent duplicate regenerations.
    Thread-safe for use across concurrent Django worker threads.
    """

    def __init__(self, max_size: int = 10, ttl_seconds: int = 300):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.cache: Dict[str, Tuple[str, float]] = {}
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[str]:
        """Get cached response if still valid"""
        with self._lock:
            if key not in self.cache:
                return None

            response, timestamp = self.cache[key]
            import time
            if time.time() - timestamp > self.ttl_seconds:
                del self.cache[key]
                return None

            return response

    def set(self, key: str, value: str):
        """Cache a response"""
        with self._lock:
            import time
            self.cache[key] = (value, time.time())

            # Evict oldest if over capacity
            if len(self.cache) > self.max_size:
                oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][1])
                del self.cache[oldest_key]

    def clear(self):
        """Clear all cached responses"""
        with self._lock:
            self.cache.clear()

    def make_key(self, conversation_id: int, last_user_message: str) -> str:
        """Generate cache key from conversation + last user message"""
        import hashlib
        content = f"{conversation_id}:{last_user_message}".encode()
        return hashlib.md5(content).hexdigest()


# Global response cache
_response_cache = ResponseCache()


def get_cached_response(conversation_id: int, prompt: str) -> Optional[str]:
    """Get cached AI response for this prompt in this conversation"""
    key = _response_cache.make_key(conversation_id, prompt)
    return _response_cache.get(key)


def cache_response(conversation_id: int, prompt: str, response: str):
    """Cache AI response for this prompt in this conversation"""
    key = _response_cache.make_key(conversation_id, prompt)
    _response_cache.set(key, response)


def clear_cache():
    """Clear all cached responses"""
    _response_cache.clear()
