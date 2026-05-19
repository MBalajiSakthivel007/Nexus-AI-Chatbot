# NEXUS CONSOLE - Context-Aware CRUD AI Chatbot

NEXUS CONSOLE is an internship project that demonstrates context-aware CRUD for an AI chatbot. The main engineering idea is simple: chat messages are not independent rows. If an old user message is edited or deleted, every later AI response may become invalid, so the backend truncates the future timeline, rebuilds context from PostgreSQL, regenerates the AI reply, and sends the fresh database state back to Angular.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Angular standalone components, TypeScript, HTML, CSS |
| Backend | Django, Django REST Framework |
| Database | PostgreSQL, optional SQLite for local fallback |
| AI | Gemini primary, Ollama/Mistral fallback |

## Core Features

- Lightweight login/signup with Django session accounts
- Guest mode for local demo usage
- Multi-chat sidebar with create-on-first-send behavior
- PostgreSQL persistence for conversations and messages
- Context-aware message edit with timeline truncation and AI regeneration
- Message delete with future-message cleanup
- Retry AI flow for failed bot responses
- Gemini health check and Ollama fallback status
- Frontend resynchronization from backend `messages[]` after every write
- Secrets stored in `.env`, with `.env.example` for setup

## Architecture

```text
Angular UI
  -> Django REST API
  -> PostgreSQL source of truth
  -> Gemini or Ollama
  -> Django response with messages[]
  -> Angular syncMessagesFromServer()
```

Angular `messages[]` is only a UI copy. PostgreSQL is the source of truth. After send, edit, delete, or retry, the frontend must use the server response or reload the selected chat.

## Context-Aware CRUD Flow

Normal CRUD updates one row. This project handles chat CRUD differently:

1. The user edits an earlier user message.
2. Django updates that message in PostgreSQL.
3. Django deletes all later messages in the same conversation.
4. Django rebuilds AI history from remaining database rows.
5. Gemini or Ollama generates a new bot reply.
6. Django saves the new bot message.
7. Angular replaces the UI state with the returned `messages[]`.

This protects the conversation from stale AI replies.

Important: truncation is permanent for the current database timeline. When an earlier user message is edited or deleted, the later message rows are deleted from PostgreSQL and replaced by the regenerated path. The current project does not keep a temporary trash or audit copy of those removed rows.

## Important API Endpoints

Base URL: `http://127.0.0.1:8000/api/`

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/` | Check Django, database, Gemini, Ollama |
| POST | `/conversation/create/` | Create a conversation |
| GET | `/auth/status/` | Check current login session |
| POST | `/auth/signup/` | Create a user account |
| POST | `/auth/login/` | Log in with username/password |
| POST | `/auth/logout/` | Log out current session |
| GET | `/conversations/` | Load sidebar conversations |
| PUT | `/conversation/rename/<id>/` | Rename a conversation |
| DELETE | `/conversation/delete/<id>/` | Delete a conversation |
| GET | `/messages/<conversation_id>/` | Load messages for one chat |
| POST | `/chat/` | Save user message and AI reply |
| PUT | `/update/<message_id>/` | Edit message and regenerate if needed |
| DELETE | `/delete/<message_id>/` | Delete message timeline and regenerate if needed |

## Database Schema

### Conversation

| Field | Purpose |
|---|---|
| `id` | Primary key |
| `title` | Sidebar title |
| `created_at` | Created timestamp |
| `updated_at` | Last update timestamp |

### Message

| Field | Purpose |
|---|---|
| `id` | Primary key |
| `text` | Message content |
| `sender` | `user` or `bot` |
| `conversation_id` | Parent conversation |
| `created_at` | Created timestamp |

## Setup

### Backend

```powershell
cd D:\my-chatbot\a_project
copy .env.example .env
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Update `.env` with your local PostgreSQL password and Gemini key.

### Frontend

```powershell
cd D:\my-chatbot\chatbot-ui
npm install
npm start
```

Open `http://localhost:4200`.

### Environment Variables

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Gemini API key |
| `GEMINI_MODEL` | Gemini model name |
| `DB_NAME` | PostgreSQL database name |
| `DB_USER` | PostgreSQL user |
| `DB_PASSWORD` | PostgreSQL password |
| `DB_HOST` | PostgreSQL host |
| `DB_PORT` | PostgreSQL port |
| `USE_SQLITE` | Set `true` only for SQLite fallback |
| `OLLAMA_URL` | Local Ollama URL |
| `OLLAMA_MODEL` | Local fallback model |
| `MAX_MESSAGE_LENGTH` | Backend message length limit |

## Demo Flow

1. Start PostgreSQL.
2. Start Django on `http://127.0.0.1:8000`.
3. Start Angular on `http://localhost:4200`.
4. Open `/api/health/` and confirm database plus at least one AI provider is ok.
5. Create a new chat by sending the first message.
6. Send a second message.
7. Edit the first user message.
8. Show that future messages are removed and a new AI response is generated.
9. Refresh the browser and show persistence.
10. Show the Django logs and PostgreSQL query output.

## PostgreSQL Verification Query

```sql
SELECT id, sender, LEFT(text, 50), conversation_id
FROM chatbot_message
WHERE conversation_id = 1
ORDER BY id;
```

Replace `1` with the active conversation id.

## Demo Screenshot Placeholders

- `screenshots/01-health.png` - health endpoint
- `screenshots/02-chat.png` - normal chat
- `screenshots/03-edit-regenerate.png` - edited message and regenerated reply
- `screenshots/04-database-query.png` - PostgreSQL verification

## Troubleshooting

| Problem | Fix |
|---|---|
| Red status dot | Start Django and check `http://127.0.0.1:8000/api/health/` |
| Database error | Confirm PostgreSQL is running and `.env` DB values are correct |
| Gemini missing | Add a real `GEMINI_API_KEY` to `.env` and restart Django |
| Gemini quota exhausted | Wait for quota reset, switch key/project, or use Ollama fallback |
| Ollama timeout | Start Ollama, load the model once with `ollama run mistral`, then retry |
| Login/signup database error | Run `python manage.py migrate` so Django auth tables exist |
| AI offline | Start Ollama or fix Gemini key/model |
| Browser shows stale result | Hard refresh with `Ctrl+F5` |
| Many empty chats | Use the sidebar delete button; new chats are created only on first send |

## Future Improvements

- Toast notifications instead of inline banners
- Dedicated Angular API service
- Separate backend AI helper module
- Automated backend tests for regeneration behavior
- Screenshot folder for final submission evidence

## Do Not Change During Final Demo

- Timeline truncation after edits/deletes
- `messages[]` response contract
- `syncMessagesFromServer()` frontend flow
- `newChat()` create-on-first-send behavior
- PostgreSQL as the source of truth
- Retry AI behavior
