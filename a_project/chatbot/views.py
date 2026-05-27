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
from .providers import AIOrchestrator, safe_call_ai
from .conversation_utils import ConversationOptimizer, get_cached_response, cache_response
import os
import datetime
import logging

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = getattr(settings, "MAX_MESSAGE_LENGTH", 4000)


def log(step, message):
    """Simple logging helper"""
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    logger.info(f"[{ts}] [{step}] {message}")


def is_system_error_text(text):
    return (text or "").startswith("SYSTEM_ERROR")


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
    """Rebuild AI memory from DB — skip SYSTEM_ERROR bot rows, optimize for long conversations."""
    return ConversationOptimizer.get_optimized_history(conversation, include_system_error=False)


def call_ai(prompt, history, task="chat", conversation=None):
    """Call AI using new provider orchestration (with fallback chain)"""
    try:
        response, provider = AIOrchestrator.call(prompt, history, task=task, conversation=conversation)
        logger.info(f"AI call succeeded with {provider}")
        return response
    except Exception as exc:
        logger.error(f"All AI providers failed: {exc}")
        raise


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

    # Check response cache to avoid duplicate regenerations
    cached = get_cached_response(conversation.id, last_user_text)
    if cached:
        log("REGEN", "Using cached response (duplicate regeneration prevention)")
        Message.objects.create(text=cached, sender="bot", conversation=conversation)
        return cached

    try:
        bot_reply = call_ai(last_user_text, history, conversation=conversation)
        cache_response(conversation.id, last_user_text, bot_reply)
    except Exception as exc:
        log("REGEN", f"AI error: {exc}")
        bot_reply = f"SYSTEM_ERROR: AI temporarily unavailable. Please retry."

    Message.objects.create(text=bot_reply, sender="bot", conversation=conversation)
    log("REGEN", f"Saved bot reply ({len(bot_reply)} chars)")
    return bot_reply


@api_view(["GET"])
def health_check(request):
    """Health check for all providers"""
    checks = {"django": "ok", "database": "unknown"}

    # Check database
    try:
        Conversation.objects.count()
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = "error"
        logger.error(f"Database health check failed: {exc}")

    # Check all AI providers
    provider_checks = AIOrchestrator.health_check()
    checks.update(provider_checks)

    # Overall status
    db_ok = checks["database"] == "ok"
    ai_ok = any(v == "ok" for k, v in provider_checks.items() if k != "django")
    all_ok = db_ok and ai_ok

    return Response({"status": "ok" if all_ok else "degraded", "checks": checks})


def system_status(request):
    html = """
    <body style="font-family:sans-serif;padding:100px;text-align:center;">
        <h1 style="color:#2563eb;">NEXUS CONSOLE</h1>
        <p style="color:#10b981;">SYSTEM STATUS: OPERATIONAL</p>
    </body>
    """
    return HttpResponse(html)


from django.views.decorators.csrf import ensure_csrf_cookie

@ensure_csrf_cookie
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
                conversation.title = call_ai(user_message, [], task="rename", conversation=conversation)
                conversation.save()
                log("DB", f"Auto-title: {conversation.title}")
            except Exception as exc:
                log("DB", f"Auto-title skipped: {exc}")

        Message.objects.create(text=user_message, sender="user", conversation=conversation)
        log("DB", "User message saved")

        history = build_chat_history(conversation)

        # Check cache for duplicate sends
        cached = get_cached_response(conversation.id, user_message)
        if cached:
            log("CHAT", "Using cached response (duplicate send prevention)")
            bot_reply = cached
        else:
            try:
                bot_reply = call_ai(user_message, history, conversation=conversation)
                cache_response(conversation.id, user_message, bot_reply)
            except Exception as exc:
                log("AI", f"Chat failed: {exc}")
                bot_reply = f"SYSTEM_ERROR: AI temporarily unavailable. Please retry."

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


from django.db.models import Q

@api_view(["GET"])
def get_conversations(request):
    log("API", "===== GET /api/conversations/ =====")
    q = request.query_params.get("q", "").strip()
    scope = conversation_scope(request)
    
    if q:
        scope = scope.filter(
            Q(title__icontains=q) | 
            Q(messages__text__icontains=q)
        ).distinct()
        
    convs = scope.order_by("-id")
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
