from django.urls import path
from .views import (
    auth_status,
    signup_user,
    login_user,
    logout_user,
    health_check,
    chat,
    get_messages_by_conversation,
    update_message,
    delete_message,
    create_conversation,
    get_conversations,
    rename_conversation,
    delete_conversation,
)

urlpatterns = [
    path("health/", health_check),
    path("auth/status/", auth_status),
    path("auth/signup/", signup_user),
    path("auth/login/", login_user),
    path("auth/logout/", logout_user),
    path("chat/", chat),
    path("update/<int:id>/", update_message),
    path("delete/<int:id>/", delete_message),
    path("conversations/", get_conversations),
    path("conversation/create/", create_conversation),
    path("conversation/rename/<int:id>/", rename_conversation),
    path("conversation/delete/<int:id>/", delete_conversation),
    path("messages/<int:conv_id>/", get_messages_by_conversation),
]
