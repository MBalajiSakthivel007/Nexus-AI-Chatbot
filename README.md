<div align="center">
  <h1>🚀 Nexus AI Console</h1>
  <p><b>An Enterprise-Grade, Multi-Model AI Chatbot Architecture</b></p>
  <p>Built to be completely unbreakable. Featuring an advanced zero-downtime AI fallback orchestrator, aggressive rate-limit handling, "Cooldown Memory," and strict PII Data Shields.</p>
</div>

---

## 💡 The Vision
Most chatbot side-projects simply connect to a single API (like OpenAI) and crash the moment they hit a rate limit or a network error. 

**Nexus AI Console is different.** 
It is engineered like a high-availability microservice. If Groq's servers go down, it fails over to Gemini in 0.001 seconds. If Gemini hits a rate limit, it cascades to OpenRouter. If the entire internet dies, it boots up a local offline Ollama model. It guarantees a response, providing a completely seamless experience to the user without ever showing an ugly "Error 500: Try again" button.

---

## 🏗️ Core Architecture & Features

### 🧠 1. The Fallback Orchestrator (Zero Downtime)
At the heart of the Django backend is the `AIOrchestrator`. It routes requests through a strict priority chain:
1. **Tier 1 (Groq):** `llama-3.1-8b-instant` — Prio 1 for extreme low-latency processing.
2. **Tier 2 (Gemini):** `gemini-2.0-flash` — Prio 2 for complex reasoning and huge context windows.
3. **Tier 3 (OpenRouter):** `llama-3.3-70b-instruct:free` — Prio 3 for heavy lifting and fallback logic.
4. **Tier 4 (Ollama):** `mistral` / `phi3` — Prio 4 for completely localized, offline fallback.

### 🛡️ 2. "Cooldown Memory" Engine
If an API provider returns an `HTTP 429 Too Many Requests`, the Orchestrator registers that provider into a **60-second Cooldown Memory**. 
*Why does this matter?* When the user fires off their next question 2 seconds later, the system doesn't waste network time querying a dead provider; it instantly skips it and routes to the next healthy node. 

### ⏱️ 3. The 20-Second Auto-Wait Loop
What happens if the user copy-pastes so fast that they exhaust the free tier limits of *every single provider globally* in the exact same millisecond? 
Instead of throwing an error, the system enters a **Silent 20-Second Auto-Wait State**. The Angular frontend dynamically displays reassuring loading text (`Thinking...` → `Processing...` → `Finding best provider...`) while the backend waits for the API quotas to clear, seamlessly delivering the final answer automatically.

### 🔒 4. PII Data Shield (Regex Redaction)
Security first. Before any text leaves the local Django server, a Regex filter sweeps the prompt and completely removes Personally Identifiable Information (Emails, Phone numbers), replacing them with `[REDACTED]`.

---

## 📡 Complete REST API Documentation

The backend is fully decoupled from the Angular frontend, communicating entirely via Django REST Framework (DRF) JSON endpoints.

| HTTP Method | API Endpoint Path | Description | Data Handling |
| :--- | :--- | :--- | :--- |
| **`GET`** | `/api/health/` | **Diagnostic Health Check**. Verifies DB and AI provider statuses. | Returns JSON status payload. |
| **`POST`** | `/api/chat/` | **Core Message Pipeline**. Triggers the AI Orchestrator and Fallback system. | Accepts `{"message": "str", "conversation_id": int}`. |
| **`GET`** | `/api/conversations/` | **Fetch All Chats**. Retrieves history sidebar items for the user. | Returns array of Conversation objects. |
| **`POST`** | `/api/conversation/create/` | **Start New Chat**. Initializes a fresh context session. | Returns new `conversation_id`. |
| **`GET`** | `/api/messages/<conv_id>/`| **Load Chat History**. Retrieves full message history for a specific chat. | Returns array of Message objects. |
| **`PUT`** | `/api/update/<msg_id>/` | **Time Travel (Edit/Retry)**. Deletes all subsequent history and regenerates AI response from edit point. | Accepts `{"text": "new prompt"}`. |
| **`DELETE`**| `/api/delete/<msg_id>/` | **Scrub Message**. Deletes a specific message from DB and context. | Returns `204 No Content`. |
| **`PUT`** | `/api/conversation/rename/<id>/` | **Manual Rename**. Overrides the AI auto-generated conversation title. | Accepts `{"title": "new name"}`. |
| **`DELETE`**| `/api/conversation/delete/<id>/` | **Delete Chat**. Wipes the entire conversation thread from DB. | Returns `204 No Content`. |

*(Note: `/api/auth/` endpoints are scaffolded for future session-based security expansion).*

---

## 💻 Tech Stack Summary

| Layer | Technologies Used | Purpose in Architecture |
| :--- | :--- | :--- |
| **Frontend UI** | Angular 18+, TypeScript, CSS3 | Single Page App, reactive state, dynamic loading cycles. |
| **Backend API** | Python 3.10, Django 5+, DRF | Core business logic, routing, AI Orchestration. |
| **Database** | PostgreSQL, SQLite (Dev) | Persistent chat histories and provider memory. |
| **AI LLMs** | Groq, Gemini, OpenRouter, Ollama | Multi-model intelligent response generation. |

---

## 🛠️ Developer Setup & Installation

### 1. Database & Backend (Django)
```bash
# Clone the repository
git clone https://github.com/MBalajiSakthivel007/Nexus-AI-Chatbot.git
cd Nexus-AI-Chatbot/a_project

# Install robust Python dependencies
pip install -r requirements.txt

# Secure Environment Configuration
# NEVER commit the .env file. Copy the example file and add your keys.
cp .env.example .env

# Run database migrations and start Gunicorn/Dev server
python manage.py migrate
python manage.py runserver
```

### 2. Client Application (Angular)
```bash
# Open a new terminal tab
cd Nexus-AI-Chatbot/chatbot-ui

# Install Node modules
npm install

# Launch local dev server
ng serve
```

### 3. Production Deployment Notes
- This system is configured with `gunicorn` in `requirements.txt` for immediate deployment on platforms like Render, AWS, or Heroku.
- Ensure `DEBUG=False` and configure `ALLOWED_HOSTS` in your production `.env`.
- Frontend can be compiled via `ng build --configuration production` and hosted freely on Vercel or Netlify.

---

<div align="center">
  <p><b>Crafted with ❤️ by Balaji Sakthivel</b></p>
  <p><i>Building scalable, resilient software for the modern web.</i></p>
</div>
