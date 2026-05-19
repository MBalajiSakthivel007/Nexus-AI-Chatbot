from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.http import HttpResponse
from django.db import transaction
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from .models import Message, Conversation
import google.generativeai as genai
import requests
import os
import datetime

_PLACEHOLDER_KEYS = {"", "test", "your_key", "your_key_here", "YOUR_KEY", "your_gemini_api_key_here"}
_raw_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
GEMINI_API_KEY = _raw_key if _raw_key.lower() not in _PLACEHOLDER_KEYS else ""
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "mistral")
MAX_MESSAGE_LENGTH = getattr(settings, "MAX_MESSAGE_LENGTH", 4000)

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """
You are a Professional Corporate Assistant. You are highly intelligent, efficient, and direct.
- You provide precise information across business, technology, and coding.
- NEVER use emojis.
- NEVER mention your name or any AI system names.
- Always maintain a professional, senior-level human tone.
"""


def log(step, message):
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{step}] {message}")


def is_system_error_text(text):
    return (text or "").startswith("SYSTEM_ERROR")


def is_timeout_error(exc):
    text = str(exc).lower()
    return "timed out" in text or "timeout" in text


def is_quota_error(exc):
    text = str(exc).lower()
    return "quota" in text or "429" in text or "rate limit" in text


def is_connection_error(exc):
    text = str(exc).lower()
    return "connection" in text or "connection refused" in text or "failed to establish" in text


def user_safe_ai_error(gemini_err=None, ollama_err=None):
    if gemini_err and is_quota_error(gemini_err):
        gemini_msg = "Gemini quota is currently exhausted"
    elif gemini_err and is_timeout_error(gemini_err):
        gemini_msg = "Gemini timed out"
    elif gemini_err:
        gemini_msg = "Gemini failed"
    else:
        gemini_msg = "Gemini was unavailable"

    if ollama_err and is_timeout_error(ollama_err):
        ollama_msg = "Ollama fallback timed out"
    elif ollama_err and is_connection_error(ollama_err):
        ollama_msg = "Ollama fallback is offline"
    elif ollama_err:
        ollama_msg = "Ollama fallback failed"
    else:
        ollama_msg = "Ollama fallback was unavailable"

    return f"AI temporarily unavailable. {gemini_msg}; {ollama_msg}. Please retry after checking the AI services."


def validate_message_text(text):
    if not text or not text.strip():
        return "Message cannot be empty"
    if len(text) > MAX_MESSAGE_LENGTH:
        return f"Message too long (max {MAX_MESSAGE_LENGTH} characters)"
    return None


def serialize_messages(conversation):
    msgs = Message.objects.filter(conversation=conversation).order_by("id")
    return [{"id": m.id, "text": m.text, "sender": m.sender} for m in msgs]


def auth_payload(request):
    if not request.user.is_authenticated:
        return {"authenticated": False, "user": None}
    return {
        "authenticated": True,
        "user": {
            "id": request.user.id,
            "username": request.user.username,
        },
    }


def conversation_scope(request):
    if request.user.is_authenticated:
        return Conversation.objects.filter(user=request.user)
    return Conversation.objects.filter(user__isnull=True)


def message_scope(request):
    if request.user.is_authenticated:
        return Message.objects.select_related("conversation").filter(conversation__user=request.user)
    return Message.objects.select_related("conversation").filter(conversation__user__isnull=True)


def build_chat_history(conversation):
    """Rebuild AI memory from DB — skip SYSTEM_ERROR bot rows."""
    msgs = Message.objects.filter(conversation=conversation).order_by("id")
    history = []
    for m in msgs:
        if m.sender == "bot" and is_system_error_text(m.text):
            continue
        history.append({
            "role": "user" if m.sender == "user" else "assistant",
            "content": m.text,
        })
    return history


def call_ollama(prompt, history):
    messages = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]
    for msg in history:
        role = "user" if msg["role"] == "user" else "assistant"
        messages.append({"role": role, "content": msg["content"]})
    if not history or history[-1]["content"] != prompt:
        messages.append({"role": "user", "content": prompt})

    resp = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={"model": OLLAMA_MODEL, "messages": messages, "stream": False},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["message"]["content"]


def call_gemini(prompt, history, task="chat"):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not set in .env file")

    model = genai.GenerativeModel(GEMINI_MODEL)

    if task == "rename":
        rename_prompt = (
            f"Summarize this first message into exactly 3 professional words "
            f"for a chat title: {prompt}. No emojis. No periods."
        )
        return model.generate_content(rename_prompt).text.strip()[:50]

    formatted_history = [
        {"role": "user", "parts": [SYSTEM_PROMPT]},
        {"role": "model", "parts": ["Acknowledged. Nexus Console online."]},
    ]
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        formatted_history.append({"role": role, "parts": [msg["content"]]})

    chat_session = model.start_chat(history=formatted_history[:-1] if formatted_history else [])
    response = chat_session.send_message(prompt)
    return response.text


def call_ai(prompt, history, task="chat"):
    try:
        log("AI", f"Using Gemini for {task}")
        return call_gemini(prompt, history, task=task)
    except Exception as gemini_err:
        log("AI", f"Gemini failed: {gemini_err}")
        try:
            if task == "rename":
                words = prompt.split()[:3]
                return " ".join(words) if words else "New Chat"
            log("AI", "Falling back to Ollama")
            return call_ollama(prompt, history)
        except Exception as ollama_err:
            log("AI", f"Ollama failed: {ollama_err}")
            raise RuntimeError(user_safe_ai_error(gemini_err, ollama_err)) from ollama_err


def truncate_messages_after(conversation, message_id):
    deleted, _ = Message.objects.filter(
        conversation=conversation, id__gt=message_id
    ).delete()
    log("TRUNCATE", f"Deleted {deleted} message(s) after id={message_id}")
    return deleted


def regenerate_bot_reply(conversation):
    history = build_chat_history(conversation)
    if not history or history[-1]["role"] != "user":
        log("REGEN", "Skipped — last message is not from user")
        return None

    last_user_text = history[-1]["content"]
    log("REGEN", f"Calling AI ({len(history)} messages in history)")
    try:
        bot_reply = call_ai(last_user_text, history)
    except Exception as exc:
        log("REGEN", f"AI error: {exc}")
        bot_reply = f"SYSTEM_ERROR: {exc}"

    Message.objects.create(text=bot_reply, sender="bot", conversation=conversation)
    log("REGEN", f"Saved bot reply ({len(bot_reply)} chars)")
    return bot_reply


def _check_gemini_light():
    if not GEMINI_API_KEY:
        return "GEMINI_API_KEY missing in .env"
    try:
        names = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
        return "ok" if names else "no models available"
    except Exception as exc:
        return str(exc)[:120]


@api_view(["GET"])
def health_check(request):
    checks = {"django": "ok", "database": "unknown", "gemini": "unknown", "ollama": "unknown"}
    try:
        Conversation.objects.count()
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = str(exc)[:120]

    checks["gemini"] = _check_gemini_light()

    try:
        requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).raise_for_status()
        checks["ollama"] = "ok"
    except Exception as exc:
        checks["ollama"] = str(exc)[:80]

    ai_ok = checks["gemini"] == "ok" or checks["ollama"] == "ok"
    all_ok = checks["database"] == "ok" and ai_ok
    return Response({"status": "ok" if all_ok else "degraded", "checks": checks})


def system_status(request):
    html = """
    <body style="font-family:sans-serif;padding:100px;text-align:center;">
        <h1 style="color:#2563eb;">NEXUS CONSOLE</h1>
        <p style="color:#10b981;">SYSTEM STATUS: OPERATIONAL</p>
    </body>
    """
    return HttpResponse(html)


@api_view(["GET"])
def auth_status(request):
    return Response(auth_payload(request))


@api_view(["POST"])
def signup_user(request):
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""

    if len(username) < 3:
        return Response({"error": "Username must be at least 3 characters"}, status=status.HTTP_400_BAD_REQUEST)
    if len(password) < 6:
        return Response({"error": "Password must be at least 6 characters"}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(username=username).exists():
        return Response({"error": "Username already exists"}, status=status.HTTP_400_BAD_REQUEST)

    user = User.objects.create_user(username=username, password=password)
    login(request, user)
    log("AUTH", f"Signup/login user={username}")
    return Response(auth_payload(request))


@api_view(["POST"])
def login_user(request):
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""
    user = authenticate(request, username=username, password=password)
    if not user:
        return Response({"error": "Invalid username or password"}, status=status.HTTP_400_BAD_REQUEST)

    login(request, user)
    log("AUTH", f"Login user={username}")
    return Response(auth_payload(request))


@api_view(["POST"])
def logout_user(request):
    username = request.user.username if request.user.is_authenticated else "anonymous"
    logout(request)
    log("AUTH", f"Logout user={username}")
    return Response({"authenticated": False, "user": None})


@api_view(["POST"])
def chat(request):
    log("API", "===== POST /api/chat/ =====")
    user_message = (request.data.get("message") or "").strip()
    conv_id = request.data.get("conversation_id")

    err = validate_message_text(user_message)
    if err:
        return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
    if not conv_id:
        return Response({"error": "conversation_id required"}, status=status.HTTP_400_BAD_REQUEST)

    conversation = get_object_or_404(conversation_scope(request), id=conv_id)

    with transaction.atomic():
        if Message.objects.filter(conversation=conversation).count() == 0:
            try:
                conversation.title = call_ai(user_message, [], task="rename")
                conversation.save()
                log("DB", f"Auto-title: {conversation.title}")
            except Exception as exc:
                log("DB", f"Auto-title skipped: {exc}")

        Message.objects.create(text=user_message, sender="user", conversation=conversation)
        log("DB", "User message saved")

        history = build_chat_history(conversation)
        try:
            bot_reply = call_ai(user_message, history)
        except Exception as exc:
            log("AI", f"Chat failed: {exc}")
            bot_reply = f"SYSTEM_ERROR: {exc}"

        Message.objects.create(text=bot_reply, sender="bot", conversation=conversation)
        log("DB", "Bot message saved")

    return Response({
        "reply": bot_reply,
        "new_title": conversation.title,
        "conversation_id": conversation.id,
        "messages": serialize_messages(conversation),
    })


@api_view(["POST"])
def create_conversation(request):
    log("API", "===== POST /api/conversation/create/ =====")
    owner = request.user if request.user.is_authenticated else None
    conv = Conversation.objects.create(title="New Chat", user=owner)
    return Response({"id": conv.id, "title": conv.title})


@api_view(["GET"])
def get_conversations(request):
    log("API", "===== GET /api/conversations/ =====")
    convs = conversation_scope(request).order_by("-id")
    return Response([{"id": c.id, "title": c.title} for c in convs])


@api_view(["GET"])
def get_messages_by_conversation(request, conv_id):
    log("API", f"===== GET /api/messages/{conv_id}/ =====")
    conv = get_object_or_404(conversation_scope(request), id=conv_id)
    return Response(serialize_messages(conv))


@api_view(["PUT"])
def update_message(request, id):
    log("API", f"===== PUT /api/update/{id}/ =====")
    new_text = (request.data.get("text") or "").strip()
    err = validate_message_text(new_text)
    if err:
        return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)

    reply = None
    with transaction.atomic():
        msg = get_object_or_404(
            message_scope(request).select_for_update(),
            id=id,
        )
        conversation = msg.conversation
        if not conversation:
            return Response({"error": "Message has no conversation"}, status=status.HTTP_400_BAD_REQUEST)
        if msg.sender != "user":
            return Response({"error": "Only user messages can be edited"}, status=status.HTTP_400_BAD_REQUEST)
        if is_system_error_text(msg.text):
            return Response({"error": "System error rows cannot be edited"}, status=status.HTTP_400_BAD_REQUEST)

        msg.text = new_text
        msg.save()
        log("STEP", f"Updated message id={id}")

        truncate_messages_after(conversation, msg.id)
        reply = regenerate_bot_reply(conversation)

    return Response({
        "status": "updated",
        "conversation_id": conversation.id,
        "reply": reply,
        "messages": serialize_messages(conversation),
    })


@api_view(["DELETE"])
def delete_message(request, id):
    log("API", f"===== DELETE /api/delete/{id}/ =====")
    reply = None

    with transaction.atomic():
        msg = get_object_or_404(
            message_scope(request).select_for_update(),
            id=id,
        )
        conversation = msg.conversation
        if not conversation:
            return Response({"error": "Message has no conversation"}, status=status.HTTP_400_BAD_REQUEST)

        conv_id = conversation.id
        deleted_id = msg.id
        truncate_messages_after(conversation, deleted_id - 1)
        log("STEP", f"Deleted message id={deleted_id} and all after")
        reply = regenerate_bot_reply(conversation)

    return Response({
        "status": "deleted",
        "conversation_id": conv_id,
        "reply": reply,
        "messages": serialize_messages(conversation),
    })


@api_view(["PUT"])
def rename_conversation(request, id):
    conv = get_object_or_404(conversation_scope(request), id=id)
    title = (request.data.get("title") or "").strip()
    if not title:
        return Response({"error": "title required"}, status=status.HTTP_400_BAD_REQUEST)
    conv.title = title[:200]
    conv.save()
    return Response({"status": "renamed", "title": conv.title})


@api_view(["DELETE"])
def delete_conversation(request, id):
    get_object_or_404(conversation_scope(request), id=id).delete()
    return Response({"status": "deleted"})
