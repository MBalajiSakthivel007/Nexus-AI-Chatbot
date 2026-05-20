# Generated migration for sticky provider support

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('chatbot', '0002_aiprovider_applicationtype_remove_message_updated_at_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='conversation',
            name='ai_provider_name',
            field=models.CharField(blank=True, default='', help_text="Sticky provider for this conversation (e.g., 'gemini', 'groq', 'ollama_primary')", max_length=50),
        ),
    ]
