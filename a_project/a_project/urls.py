from django.contrib import admin
from django.urls import path, include
from chatbot.views import system_status

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', system_status),
    path('api/', include('chatbot.urls')),
]
