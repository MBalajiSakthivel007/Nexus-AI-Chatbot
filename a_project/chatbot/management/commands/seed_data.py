from django.core.management.base import BaseCommand
from chatbot.models import AIProvider, ApplicationType

class Command(BaseCommand):
    help = 'Seed database with default AI providers and application types'

    def add_arguments(self, parser):
        parser.add_argument('--database', type=str, default='default', help='Specifies the database to use')

    def handle(self, *args, **options):
        db = options['database']
        
        # Create default AI providers
        providers_data = [
            {
                'provider': 'ollama',
                'name': 'Ollama (tinyllama)',
                'api_url': 'http://localhost:11434',
                'is_active': False
            },
            {
                'provider': 'gemini',
                'name': 'Google Gemini',
                'api_url': 'https://generativelanguage.googleapis.com',
                'api_key': 'AQ.Ab8RN6JoD4bArFthIXWNrxGNIh9WYvRYc9qRodw-wyvwZ4eX4Q',
                'is_active': True
            },
        ]

        for provider_data in providers_data:
            AIProvider.objects.using(db).update_or_create(
                provider=provider_data['provider'],
                defaults={
                    'name': provider_data['name'],
                    'api_url': provider_data['api_url'],
                    'api_key': provider_data.get('api_key', ''),
                    'is_active': provider_data['is_active']
                }
            )

        # Create default application types
        app_types_data = [
            {
                'name': 'Sovereign Core',
                'description': 'General purpose high-intelligence assistant',
                'emoji': '⚛️',
                'system_prompt': 'You are a high-level executive assistant. Be concise, professional, and adaptive.'
            },
            {
                'name': 'Math Professor',
                'description': 'Advanced Mathematics & LaTeX Rendering',
                'emoji': '🧮',
                'system_prompt': 'You are a mathematics professor. Solve problems step-by-step using LaTeX strictly ($...$).'
            },
        ]

        for app_type_data in app_types_data:
            ApplicationType.objects.using(db).update_or_create(
                name=app_type_data['name'],
                defaults={
                    'description': app_type_data['description'],
                    'emoji': app_type_data['emoji'],
                    'system_prompt': app_type_data['system_prompt'],
                    'is_active': True
                }
            )

        self.stdout.write(self.style.SUCCESS(f'Seeding complete for database: {db}'))
