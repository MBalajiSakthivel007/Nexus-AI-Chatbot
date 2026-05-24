# Nexus AI Chatbot 🤖

An enterprise-grade, high-performance AI Chatbot featuring a custom **multi-provider fallback orchestration system**, dynamic loading UI, and strict data privacy shields. 

Built with **Django (PostgreSQL)** for the robust backend and **Angular** for the seamless, interactive frontend interface.

## 🌟 Key Features

### 1. Advanced AI Orchestration & Fallback Engine
Never experience downtime. The orchestrator automatically routes requests through a priority chain of AI models. If one API is exhausted or offline, it instantly (0ms delay) falls back to the next available provider.
- **Tier 1:** Groq (Llama 3.1 8B Instant) - *Ultra-low latency*
- **Tier 2:** Gemini (2.0 Flash) - *High logic and long context*
- **Tier 3:** OpenRouter (Llama 3.3 70B Instruct) - *Heavy reasoning*
- **Tier 4:** Ollama (Mistral/Phi3) - *Local offline fallback*

### 2. Smart "Cooldown Memory" & Rate Limit Handling
If the system detects an API provider is rate-limited (`HTTP 429`), it places that provider into a 60-second cooldown memory block. Subsequent rapid-fire questions bypass the blocked provider entirely, saving network overhead and ensuring the user gets the fastest response possible.

If *all* cloud providers hit limits simultaneously, the system triggers a seamless **20-second Auto-Retry Wait Loop** while displaying professional, dynamic loading messages to the user (`Thinking...` → `Processing...` → `Switching Provider...`).

### 3. Data Privacy Shield (PII Redaction)
Before any message is sent to an external AI API, the local Django backend strips out Personally Identifiable Information (PII) such as emails and phone numbers, replacing them with `[REDACTED]`.

### 4. Enterprise-Ready Frontend (Angular)
- Clean, responsive UI with smart auto-scrolling.
- **Message CRUD:** Edit sent messages (which rewrites AI history context) or delete messages dynamically.
- **Conversation Management:** Auto-generates titles for chats, renames, and manages history cleanly.
- Strict blank-input protection and robust loading states without exposing raw error messages or "Retry" buttons.

---

## 🛠️ Technology Stack

- **Backend:** Python, Django, Django REST Framework (DRF)
- **Database:** PostgreSQL (with SQLite fallback for local testing)
- **Frontend:** Angular, TypeScript, HTML/CSS
- **APIs:** Groq, Google Gemini, OpenRouter
- **Local AI:** Ollama

---

## 🚀 Setup & Installation

### Prerequisites
- Python 3.10+
- Node.js 18+ & Angular CLI
- PostgreSQL (Optional, defaults to SQLite if not configured)

### 1. Backend Setup
```bash
# Navigate to project
cd a_project

# Install dependencies
pip install -r requirements.txt

# Create .env file from template
cp .env.example .env
# Edit .env and add your API keys!

# Run migrations and start server
python manage.py migrate
python manage.py runserver
```

### 2. Frontend Setup
```bash
# Navigate to UI directory
cd chatbot-ui

# Install dependencies
npm install

# Start development server
ng serve
```

### 3. Production Deployment
For production, the backend uses `gunicorn` and should be placed behind an Nginx reverse proxy. The frontend should be built via `ng build --configuration production` and served statically via Vercel, Netlify, or standard web servers.

---

## 🔒 Security Note
**Never commit your `.env` file.** This repository is configured to ignore `.env` files automatically to protect your API keys.

---
*Architected and developed by Balaji Sakthivel.*
