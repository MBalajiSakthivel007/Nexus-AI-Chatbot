<div align="center">
  <h1>🚀 Nexus AI Console</h1>
  <p><b>A Multi-Provider AI Chatbot with Automatic Fallback</b></p>
  <p>Angular + Django chatbot that keeps answering when an AI provider fails, using an orchestrator with timeouts, cooldowns and automatic fallback across Gemini, Groq, OpenRouter and Ollama.</p>
</div>

---

## 💡 The Idea
Most chatbot projects connect to a single AI API and stop working the moment that API hits a rate limit or a network error.

**Nexus AI Console** routes every message through an orchestrator. If one provider fails or times out, it moves to the next one. If every cloud provider is rate-limited, it waits and retries. As a last resort it can use a local Ollama model, so it can still answer offline.

---

## 🏗️ Core Architecture & Features

### 🧠 1. The Fallback Orchestrator
The `AIOrchestrator` in `a_project/chatbot/providers.py` tries providers in this order:

| Order | Provider | Default model | Timeout |
| :--- | :--- | :--- | :--- |
| 1 | Gemini | `gemini-2.0-flash` | 45 s |
| 2 | Groq | `llama-3.1-8b-instant` | 15 s |
| 3 | OpenRouter | `meta-llama/llama-3.3-70b-instruct:free` | 30 s |
| 4 | Ollama (local) | `mistral`, then `phi3` | 30 s |

- **Sticky provider:** the provider that last answered a conversation is tried first for that conversation.
- Providers without an API key (or an unreachable Ollama) are skipped automatically.
- Models can be changed with environment variables (see `a_project/.env.example`).

### 🛡️ 2. Cooldown Memory
If a provider fails **3 times within 120 seconds**, it is put on a **30-second cooldown** and skipped, so the next message does not waste time on a failing provider.

### ⏱️ 3. Auto-Wait and Retry
If every cloud provider is rate-limited, the backend waits **20 seconds** and tries once more (maximum 2 attempts). Meanwhile the Angular UI shows loading text (`Thinking...` → `Processing...` → `Finding best provider...`). If everything still fails, the user sees *"AI temporarily unavailable. Please retry."* instead of a crash.

### 🔒 4. Data Shield
Before a message is sent from the Angular app, a regex filter replaces email addresses and 10-digit phone numbers with `[REDACTED]`. This applies to new messages and edited messages.

### 🩺 5. Health Check
`GET /api/health/` checks the database and every provider and returns `ok` or `degraded`. The status light in the UI shows which providers are ready.

---

## 📡 REST API

| Method | Endpoint | Description | Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health/` | Database and AI provider status | – |
| `GET` | `/api/auth/status/` | Current login state (also sets the CSRF cookie) | – |
| `POST` | `/api/auth/signup/` | Create an account and log in | `{"username", "password"}` |
| `POST` | `/api/auth/login/` | Log in | `{"username", "password"}` |
| `POST` | `/api/auth/logout/` | Log out | – |
| `POST` | `/api/chat/` | Send a message through the orchestrator | `{"message": "str", "conversation_id": int}` |
| `GET` | `/api/conversations/` | List chats (`?q=` searches titles and messages) | – |
| `POST` | `/api/conversation/create/` | Start a new chat | – |
| `PUT` | `/api/conversation/rename/<id>/` | Rename a chat | `{"title": "new name"}` |
| `DELETE` | `/api/conversation/delete/<id>/` | Delete a chat | – |
| `GET` | `/api/messages/<conv_id>/` | Load a chat's messages | – |
| `PUT` | `/api/update/<msg_id>/` | Edit a message: deletes later messages and regenerates the reply | `{"text": "new prompt"}` |
| `DELETE` | `/api/delete/<msg_id>/` | Delete a message and everything after it | – |

Guests (not logged in) can chat too; their chats are kept separate from logged-in users' chats.

---

## 💻 Tech Stack

| Layer | Technologies | Purpose |
| :--- | :--- | :--- |
| **Frontend** | Angular 17, TypeScript, CSS3, marked + highlight.js | Single-page chat UI with Markdown and code highlighting |
| **Backend** | Python 3.10+, Django 5, Django REST Framework | REST API, sessions, AI orchestration |
| **Database** | SQLite (local) or PostgreSQL | Conversations and messages |
| **AI providers** | Gemini, Groq, OpenRouter, Ollama | Response generation with fallback |

---

## 🛠️ Setup

### Requirements
- **Python 3.10 or newer**
- **Node.js 18 or 20 LTS** (Angular 17 supports these)
- At least **one AI API key**, e.g. a free key from [Groq](https://console.groq.com/keys) or [Google AI Studio](https://aistudio.google.com/app/apikey)
- PostgreSQL is **optional**: SQLite works out of the box

### Option A: one click (Windows)
Double-click **`START_NEXUS.bat`** in the project folder. It checks Python and Node, installs the packages, creates `a_project/.env` (asking for your API keys), creates the database tables, and starts both servers.

### Option B: manual
```bash
# Backend
cd a_project
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS/Linux: cp .env.example .env
# edit .env and add at least one API key
python manage.py migrate
python manage.py runserver 8000
```

```bash
# Frontend (new terminal)
cd chatbot-ui
npm install
npx ng serve --open
```

Then open **http://localhost:4200**. Check the backend at **http://localhost:8000/api/health/**.

### Troubleshooting
| What you see | Cause | Fix |
| :--- | :--- | :--- |
| `Backend offline` / `Could not create chat` | Django is not running on port 8000 | Start the backend (Option A or B) |
| `DB ok - AI offline` | No provider is available | Add an API key to `a_project/.env` and restart Django |
| `migrate` fails with a PostgreSQL error | PostgreSQL not installed or wrong password | Set `USE_SQLITE=true` in `.env`, or fix the `DB_*` values |

### Deployment notes
- `render.yaml` deploys the backend on Render with Gunicorn and PostgreSQL. Add your API keys in the Render dashboard; they are not stored in the repo.
- Set `DEBUG=false`, a strong `DJANGO_SECRET_KEY`, and `FRONTEND_URL` in production.
- Build the frontend with `ng build --configuration production` and host it on Vercel or Netlify; `environment.prod.ts` holds the backend URL.

---

<div align="center">
  <p><b>Built by Balaji Sakthivel</b></p>
</div>
