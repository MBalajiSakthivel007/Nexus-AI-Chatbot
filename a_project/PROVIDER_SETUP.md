# Multi-Provider AI Setup Guide

NEXUS CONSOLE now supports multiple AI providers with automatic fallback and sticky sessions.

## Supported Providers

1. **Gemini** (Primary) - Fast, quota-aware
2. **Groq** (Secondary) - Ultra-low latency  
3. **OpenRouter** (Tertiary) - Model selection
4. **Ollama phi3** (Local fallback) - Privacy-first
5. **Ollama mistral** (Local fallback) - Privacy-first

## Provider Priority Chain

The system automatically falls back through providers in this order:
```
Gemini → Groq → OpenRouter → Ollama phi3 → Ollama mistral
```

If a provider fails repeatedly (3+ failures in 2 minutes), it enters a 60-second cooldown and the system automatically skips to the next provider.

## Configuration

### Environment Variables

```bash
# Gemini
GEMINI_API_KEY=your_gemini_key_here
GEMINI_MODEL=gemini-2.0-flash          # Default

# Groq (optional)
GROQ_API_KEY=your_groq_key_here
GROQ_MODEL=llama3-8b-8192              # Default

# OpenRouter (optional)
OPENROUTER_API_KEY=your_openrouter_key
OPENROUTER_MODEL=meta-llama/llama-2-70b-chat  # Default

# Ollama (optional, local)
OLLAMA_URL=http://localhost:11434       # Default
OLLAMA_PRIMARY_MODEL=mistral
OLLAMA_SECONDARY_MODEL=phi3

# Database
DB_NAME=nexus_db
DB_USER=postgres
DB_PASSWORD=yourpassword
DB_HOST=localhost
DB_PORT=5432
USE_SQLITE=false                        # Set to true for SQLite fallback

# System
MAX_MESSAGE_LENGTH=4000
SESSION_TIMEOUT_SECONDS=3600
DEBUG=true
```

### Minimal Setup (Gemini Only)

```bash
GEMINI_API_KEY=sk-...
GEMINI_MODEL=gemini-2.0-flash
OLLAMA_URL=http://localhost:11434  # For fallback only
```

### Full Setup (All Providers)

```bash
# Primary
GEMINI_API_KEY=sk-...
GEMINI_MODEL=gemini-2.0-flash

# Secondary
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama3-8b-8192

# Tertiary
OPENROUTER_API_KEY=sk-or-...
OPENROUTER_MODEL=meta-llama/llama-2-70b-chat

# Local fallbacks
OLLAMA_URL=http://localhost:11434
OLLAMA_PRIMARY_MODEL=mistral
OLLAMA_SECONDARY_MODEL=phi3
```

### Ollama Setup

Before using Ollama fallbacks, ensure models are installed:

```bash
# Terminal 1: Start Ollama server
ollama serve

# Terminal 2: Download models (if not already installed)
ollama pull mistral
ollama pull phi3
```

Verify Ollama is available:
```bash
curl http://localhost:11434/api/tags
```

## Timeout Strategy

Each provider has optimized timeout values to prevent UI freezing:

| Provider | Timeout | Notes |
|----------|---------|-------|
| Gemini | 12s | Generous for complex queries |
| Groq | 10s | Ultra-fast inference |
| OpenRouter | 10s | Depends on selected model |
| Ollama phi3 | 18s | Local, CPU-bound |
| Ollama mistral | 18s | Local, larger model |

Total fallback chain takes ~50s maximum before giving user-safe error message.

## Sticky Provider Sessions

The system maintains provider consistency per conversation:

1. **First successful call** → That provider becomes "sticky" for the conversation
2. **While healthy** → Continue using that provider
3. **On repeated failure** → Automatically try next provider
4. **On cooldown** → Skip to next available provider

This ensures:
- Consistent tone and response quality
- Reduced provider switching
- Better user experience

## Health Checks

The system performs automated health checks every 30 seconds:

```
GET /api/health/
```

Response includes status for all providers:
```json
{
  "status": "ok",
  "checks": {
    "django": "ok",
    "database": "ok",
    "gemini": "ok",
    "groq": "unavailable",
    "openrouter": "ok",
    "ollama": "ok"
  }
}
```

Frontend shows provider status in the header:
- `Gemini ready` - Using Gemini
- `Groq ready` - Using Groq  
- `Ollama ready` - Using local fallback
- `DB ok - AI offline` - Database working, all AI providers failed
- `Backend offline` - Django not responding

## Error Handling

### User-Facing Errors

Users never see:
- Raw API error messages
- Stack traces
- Provider-specific internals
- Quota/rate limit details

Instead, they see:
- `"AI temporarily unavailable. Please retry."`
- Retry button to re-attempt with fallback chain

### Automatic Recovery

The system automatically:
1. Skips providers in cooldown
2. Falls back to next healthy provider
3. Retries with fresh API connection
4. Clears error state on successful call

### Retry Behavior

Users can retry via:
1. **"Retry AI" button** - On error message
2. **Edit last message** - Triggers regeneration
3. **Delete + regenerate** - Full conversation recomputation

Each retry goes through the full provider chain again.

## Long Conversation Optimization

For conversations > 20 messages:
- System automatically creates context summary
- Recent messages kept in full detail
- Older messages summarized with topic preservation
- Regeneration correctness maintained
- No synthetic message injection

This prevents token budget exhaustion on Gemini/Groq.

## Response Caching

Identical prompts in the same conversation are cached for 5 minutes:
- Prevents duplicate regenerations
- Reduces API costs
- Speeds up rapid retries
- Automatic cache clearing on new messages

## Monitoring & Debugging

### Backend Logs

Check Django logs for provider activity:
```
[14:22:45] [AI] Attempting provider: gemini
[14:22:48] [AI] Success with gemini
```

```
[14:22:49] [AI] Attempting provider: gemini
[14:22:52] [AI] Provider gemini failed (timeout): ...
[14:22:52] [AI] Attempting provider: groq
[14:22:55] [AI] Success with groq
```

### Frontend Logs

Browser console shows:
- HTTP request/response times
- Provider failures
- Cache hits
- Synchronization events

Enable debug logging:
```typescript
// In chat.ts
logger.debug(`Provider call took ${duration}ms`);
```

## API Reference

### Create Conversation
```
POST /api/conversation/create/
```

### Send Message
```
POST /api/chat/
Body: {
  "message": "Your prompt here",
  "conversation_id": 123
}
```

### Retry/Edit (Regenerate)
```
PUT /api/update/456/
Body: {
  "text": "Edited message or original for retry"
}
```

### Delete Message
```
DELETE /api/delete/456/
```

## Performance Tuning

### For Low-Latency
- Prioritize Groq (10s timeout)
- Set GROQ_MODEL to faster variant
- Use Ollama for local-only deployments

### For Accuracy
- Prioritize Gemini (12s timeout)
- Use larger OpenRouter model
- Keep context window < 10 messages for long sessions

### For Cost Efficiency
- Enable Ollama local models as primary
- Set lower MAX_MESSAGE_LENGTH
- Cache all responses

## Troubleshooting

### "AI temporarily unavailable"

1. Check health endpoint: `GET /api/health/`
2. Verify API keys in `.env`
3. Check provider service status:
   - Gemini: https://status.cloud.google.com
   - Groq: https://groq.com
   - Ollama: `curl http://localhost:11434/api/tags`

### Provider in Cooldown

Check logs for repeated failures:
```
[ERROR] Provider gemini failed (quota): quota exceeded
[ERROR] Provider gemini failed (quota): quota exceeded
[ERROR] Provider gemini failed (quota): quota exceeded
[WARN] Provider gemini in cooldown for 60s
```

Wait 60 seconds, then retry. System will automatically fallback to next provider.

### Ollama Not Responding

```bash
# Verify running
pgrep ollama

# Start if needed
ollama serve

# Check models
curl http://localhost:11434/api/tags

# Test call
curl http://localhost:11434/api/chat \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mistral",
    "messages": [{"role": "user", "content": "hello"}],
    "stream": false
  }'
```

## Migration from Single Provider

If upgrading from single-provider setup:

1. **No database migration needed** - ai_provider_name field is backward compatible
2. **Environment variables** - Old GEMINI_* still work, new GROQ_/OPENROUTER_/OLLAMA_* are optional
3. **Behavior** - Falls back through chain automatically, no user action required
4. **Sticky sessions** - New conversations start with Gemini, then stick to first successful provider

## Production Deployment

### Recommended Setup
- **Primary**: Gemini (reliable, accurate)
- **Secondary**: Groq (fast fallback)
- **Tertiary**: OpenRouter (model variety)
- **Local**: Ollama phi3 (privacy, offline mode)

### Monitoring Checklist
- [ ] Health endpoint returning "ok"
- [ ] No providers in cooldown continuously
- [ ] Response times < 15s for Gemini
- [ ] Response times < 10s for Groq
- [ ] Ollama online if using as fallback
- [ ] Cache hit rate > 20% on repeat sessions

### Scaling Considerations
- Cache is in-memory (1GB per 10k responses)
- Database query per message (consider indexing conversation_id)
- Provider calls are sequential (not parallel) for safety
- Long conversations optimized to first 20 messages

## Support

For issues:
1. Check logs: `django logs` and browser console
2. Verify `.env` configuration
3. Test health endpoint
4. Check provider service status
5. Retry with explicit provider via conversation settings
