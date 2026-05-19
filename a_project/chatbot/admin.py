from django.contrib import admin
from .models import Message, Conversation

# Register both models so you can inspect them
# in Django Admin panel at: http://127.0.0.1:8000/admin/

class MessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'sender', 'text', 'conversation', 'created_at')

class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'created_at')

admin.site.register(Message, MessageAdmin)
admin.site.register(Conversation, ConversationAdmin)
