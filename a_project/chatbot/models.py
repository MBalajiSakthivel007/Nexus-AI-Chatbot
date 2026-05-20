from django.db import models
from django.contrib.auth.models import User
import requests
from django.db.models.signals import post_save
from django.dispatch import receiver
import threading

# ============================================================
# AIProvider = Configuration for Gemini, Ollama, etc.
# ============================================================
class AIProvider(models.Model):
    PROVIDER_CHOICES = [
        ('ollama', 'Ollama (Local)'),
        ('openai', 'OpenAI'),
        ('anthropic', 'Claude (Anthropic)'),
        ('gemini', 'Google Gemini'),
    ]
    
    provider   = models.CharField(max_length=20, choices=PROVIDER_CHOICES)
    name       = models.CharField(max_length=100)
    api_key    = models.CharField(max_length=500, blank=True, null=True)
    api_url    = models.CharField(max_length=500, default="http://localhost:11434")
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.provider} - {self.name}"

# ============================================================
# ApplicationType = Different Chat Modes (Math, Code, etc.)
# ============================================================
class ApplicationType(models.Model):
    name          = models.CharField(max_length=100)
    description   = models.TextField()
    system_prompt = models.TextField()
    emoji         = models.CharField(max_length=10, default="💬")
    is_active     = models.BooleanField(default=True)

    def __str__(self):
        return self.name

# ============================================================
# Conversation = One full chat session (Linked to User)
# ============================================================
class Conversation(models.Model):
    user             = models.ForeignKey(User, on_delete=models.CASCADE, related_name='conversations', null=True, blank=True)
    title            = models.CharField(max_length=200, default="New Chat")
    application_type = models.ForeignKey(ApplicationType, on_delete=models.SET_NULL, null=True, blank=True)
    ai_provider      = models.ForeignKey(AIProvider, on_delete=models.SET_NULL, null=True, blank=True)
    ai_provider_name = models.CharField(max_length=50, default="", blank=True, help_text="Sticky provider for this conversation (e.g., 'gemini', 'groq', 'ollama_primary')")
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username if self.user else 'Guest'} - {self.title}"

# ============================================================
# Message = Single chat bubble
# ============================================================
class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages', null=True, blank=True)
    text         = models.TextField()
    sender       = models.CharField(max_length=10)   # "user" or "bot"
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"[{self.sender}] {self.text[:40]}"

# ─── GOOGLE SHEETS LIVE SYNC ────────────────────────────────
# Paste your App Script URL here
GOOGLE_SHEET_WEBHOOK_URL = "https://script.google.com/macros/s/YOUR_URL_HERE/exec"

@receiver(post_save, sender=Message)
def sync_to_google_sheets(sender, instance, created, **kwargs):
    if created and GOOGLE_SHEET_WEBHOOK_URL != "https://script.google.com/macros/s/YOUR_URL_HERE/exec":
        def send_data():
            try:
                payload = {
                    "user": instance.conversation.user.username if instance.conversation.user else "Guest",
                    "mode": instance.conversation.application_type.name if instance.conversation.application_type else "General",
                    "sender": instance.sender,
                    "text": instance.text
                }
                requests.post(GOOGLE_SHEET_WEBHOOK_URL, json=payload, timeout=5)
            except:
                pass # Prevent breaking the app if internet is slow

        # Run in background thread so the chatbot stays FAST
        threading.Thread(target=send_data).start()
