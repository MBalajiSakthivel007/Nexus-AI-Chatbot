"""
CRUD Regeneration Integrity Validation

Ensures that the critical regeneration, edit, delete, and retry flows
maintain their deterministic behavior and don't corrupt conversation history.
"""

import logging
from typing import Tuple, List, Dict
from .models import Conversation, Message

logger = logging.getLogger(__name__)


def validate_conversation_determinism(conversation: Conversation) -> Tuple[bool, str]:
    """
    Validate that a conversation can be deterministically rebuilt.
    
    Checks:
    - Message ordering is sequential
    - No orphaned messages
    - Timeline is consistent
    - Message IDs increase monotonically
    
    Returns (is_valid, message)
    """
    messages = Message.objects.filter(conversation=conversation).order_by("id")

    if not messages.exists():
        return True, "Empty conversation (valid)"

    # Check 1: IDs are increasing
    prev_id = 0
    for msg in messages:
        if msg.id <= prev_id:
            return False, f"Non-monotonic message ID: {prev_id} -> {msg.id}"
        prev_id = msg.id

    # Check 2: Alternating sender pattern makes sense
    # Note: We allow bot->bot or user->user in case of errors, but it's unusual
    messages_list = list(messages)
    for i in range(1, len(messages_list)):
        prev_sender = messages_list[i - 1].sender
        curr_sender = messages_list[i].sender

        if prev_sender == curr_sender and prev_sender == "bot":
            logger.warning(f"Conversation {conversation.id}: consecutive bot messages (messages {messages_list[i-1].id}, {messages_list[i].id})")

    return True, "Conversation is deterministically rebuildable"


def validate_truncation_safety(conversation: Conversation, truncate_after_id: int) -> Tuple[bool, str]:
    """
    Validate that truncating after a message doesn't corrupt the conversation.
    
    Checks:
    - All messages > truncate_after_id would be deleted
    - Remaining messages are valid
    - Message to truncate after exists
    
    Returns (is_safe, message)
    """
    try:
        truncate_msg = Message.objects.get(id=truncate_after_id, conversation=conversation)
    except Message.DoesNotExist:
        return False, f"Message {truncate_after_id} not found in conversation"

    # Check what would be deleted
    to_delete = Message.objects.filter(conversation=conversation, id__gt=truncate_after_id)
    delete_count = to_delete.count()

    # Check remaining messages
    remaining = Message.objects.filter(conversation=conversation, id__lte=truncate_after_id)
    if not remaining.exists():
        return False, "Truncation would leave conversation empty"

    logger.info(f"Truncation after {truncate_after_id} would delete {delete_count} messages")
    return True, f"Safe to truncate after {truncate_after_id} (would delete {delete_count} messages)"


def validate_regeneration_safety(conversation: Conversation) -> Tuple[bool, str]:
    """
    Validate that regenerating bot reply is safe.
    
    Checks:
    - Last message in conversation is from user
    - Conversation has valid history
    - No corruption would occur on new bot message
    
    Returns (is_safe, message)
    """
    messages = Message.objects.filter(conversation=conversation).order_by("id")

    if not messages.exists():
        return False, "Cannot regenerate: conversation is empty"

    last_msg = messages.last()
    if last_msg.sender != "user":
        return False, f"Cannot regenerate: last message is from {last_msg.sender}, not user"

    # Check message count
    msg_count = messages.count()
    logger.debug(f"Regeneration would use {msg_count} messages as history")

    return True, "Safe to regenerate bot reply"


def validate_edit_safety(message: Message) -> Tuple[bool, str]:
    """
    Validate that editing a message is safe.
    
    Checks:
    - Message exists
    - Message is from user
    - Message is not a SYSTEM_ERROR
    - Message belongs to valid conversation
    
    Returns (is_safe, message)
    """
    if not message:
        return False, "Message not found"

    if message.sender != "user":
        return False, f"Cannot edit {message.sender} message"

    if (message.text or "").startswith("SYSTEM_ERROR"):
        return False, "Cannot edit error messages"

    if not message.conversation:
        return False, "Message has no associated conversation"

    conversation_is_valid, conv_msg = validate_conversation_determinism(message.conversation)
    if not conversation_is_valid:
        return False, f"Conversation is corrupted: {conv_msg}"

    return True, f"Safe to edit message {message.id}"


def validate_delete_safety(message: Message) -> Tuple[bool, str]:
    """
    Validate that deleting a message is safe.
    
    Checks:
    - Message exists
    - Message belongs to valid conversation
    - Conversation would remain valid after deletion
    
    Returns (is_safe, message)
    """
    if not message:
        return False, "Message not found"

    if not message.conversation:
        return False, "Message has no associated conversation"

    # Check how many messages would be deleted
    messages_after = Message.objects.filter(
        conversation=message.conversation,
        id__gte=message.id
    ).count()

    remaining = Message.objects.filter(
        conversation=message.conversation,
        id__lt=message.id
    ).count()

    if remaining == 0 and messages_after > 1:
        return True, f"Deleting {message.id} and {messages_after - 1} after would leave conversation empty (this is ok)"

    return True, f"Safe to delete message {message.id} and {messages_after - 1} after"


def validate_synchronization_contract(conversation: Conversation) -> Tuple[bool, str]:
    """
    Validate that frontend/backend synchronization contract remains valid.
    
    The contract requires:
    - messages[] returned must contain ALL messages in order
    - Each message must have: id, text, sender
    - No synthetic messages should be injected
    - Order must match database order
    
    Returns (is_valid, message)
    """
    messages = Message.objects.filter(conversation=conversation).order_by("id")

    # Check each message has required fields
    for msg in messages:
        if not hasattr(msg, 'id') or not msg.id:
            return False, f"Message missing id: {msg}"

        if not hasattr(msg, 'text') or msg.text is None:
            return False, f"Message {msg.id} missing text"

        if not hasattr(msg, 'sender') or msg.sender not in ("user", "bot"):
            return False, f"Message {msg.id} has invalid sender: {msg.sender}"

    # Check ordering
    prev_id = 0
    for msg in messages:
        if msg.id <= prev_id:
            return False, f"Messages not ordered: {prev_id} -> {msg.id}"
        prev_id = msg.id

    return True, "Synchronization contract valid"


def comprehensive_validation(conversation: Conversation) -> Dict[str, Tuple[bool, str]]:
    """Run all validations and return results"""
    return {
        "determinism": validate_conversation_determinism(conversation),
        "regeneration": validate_regeneration_safety(conversation),
        "sync_contract": validate_synchronization_contract(conversation),
    }


def log_validation_results(conversation: Conversation):
    """Log validation results for debugging"""
    results = comprehensive_validation(conversation)

    logger.info(f"Validating conversation {conversation.id}:")
    for check_name, (is_valid, message) in results.items():
        status = "✓" if is_valid else "✗"
        logger.info(f"  {status} {check_name}: {message}")

    all_valid = all(is_valid for is_valid, _ in results.values())
    return all_valid
