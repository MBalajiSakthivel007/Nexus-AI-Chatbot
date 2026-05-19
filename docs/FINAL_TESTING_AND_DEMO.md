# Final Testing And Demo Checklist

## Stability Status

Core architecture is complete. The final phase should focus on verification, documentation, and demo safety. Avoid backend/frontend rewrites unless a real blocking bug appears.

## Complete Testing Matrix

| Area | Test | Expected Result |
|---|---|---|
| Health | Open `/api/health/` | Django and database ok, Gemini or Ollama ok |
| Send | Send first message in new chat | Conversation created once, user and bot messages saved |
| Send | Press Send twice quickly on new chat | No duplicate conversation should be created |
| Edit | Edit first user message | Future timeline is deleted and bot reply regenerates |
| Delete | Delete a user message | Selected message and future messages are removed |
| Retry | Retry after `SYSTEM_ERROR` | Last user message regenerates a bot reply |
| Rename | Rename sidebar chat | Sidebar title updates after reload |
| Sidebar | Switch chats | Correct messages load from database |
| Refresh | Press F5 | Conversations and messages persist |
| Timeout | Stop AI or network | Error banner appears; UI does not freeze |
| Backend offline | Stop Django | Status becomes offline or send shows error |

## Edge Cases

- Empty message should not send.
- Message over 4000 characters should be blocked.
- Editing to empty text should be blocked.
- Switching chats while send/regeneration is running should be blocked.
- `SYSTEM_ERROR` bot rows should not enter AI history.
- Deleting the selected open conversation should clear the UI.

## Regression Checklist

- `update_message()` still truncates future messages.
- `delete_message()` still truncates future timeline.
- Truncated future messages are permanently removed from PostgreSQL, then replaced by the regenerated path.
- Regeneration still rebuilds history from PostgreSQL.
- All write APIs still return `messages`.
- Angular still calls `syncMessagesFromServer()` after write APIs.
- `newChat()` still does not create a backend row.
- Retry AI still uses the last user message.

## Synchronization Checklist

- After send: UI matches database.
- After edit: UI matches regenerated database timeline.
- After delete: UI matches database.
- After retry: `SYSTEM_ERROR` is replaced or followed by regenerated state.
- After refresh: browser state loads from PostgreSQL, not local memory.

## AI Failure Checklist

- Missing Gemini key shows degraded health.
- Invalid Gemini key falls back to Ollama if available.
- Ollama offline produces a `SYSTEM_ERROR` bot message.
- Retry AI button appears for `SYSTEM_ERROR`.
- Failed AI rows are skipped when building future history.

## Demo Risk Checklist

- Restart Django after editing `.env`.
- Keep `/api/health/` open in one tab.
- Keep Angular open in one tab.
- Keep Django terminal visible for logs.
- Keep PostgreSQL query ready.
- Use short, simple prompts during demo.
- Do not demo optional features first.

## Five-Minute Demo Script

1. "This is NEXUS CONSOLE, a context-aware CRUD chatbot."
2. "The key point is that editing a previous user message invalidates future AI context."
3. Send: `Plan a simple internship project demo.`
4. Send: `Add a database verification step.`
5. Edit the first user message to: `Plan a simple Django Angular chatbot demo.`
6. Point out that later messages were truncated and a new bot reply was regenerated.
7. Refresh the browser and show the same conversation persists.
8. Show Django logs with `[TRUNCATE]` and `[REGEN]`.
9. Run the PostgreSQL query and show message rows in order.
10. Close with: "PostgreSQL is the source of truth; Angular resyncs after every write."

## Viva Q&A

| Question | Short Answer |
|---|---|
| Why is this not normal CRUD? | Because old message edits change future AI context, so future replies must be deleted and regenerated. |
| Why PostgreSQL? | It is the durable source of truth for conversations and messages. |
| Why not trust Angular state? | Browser state can become stale; the backend returns the database state after every write. |
| What happens when AI fails? | A `SYSTEM_ERROR` row is saved, skipped from future AI history, and the user can retry. |
| Why create chat only on first send? | It prevents duplicate empty chats in the sidebar. |
| What is the fallback plan? | Gemini is primary; Ollama/Mistral can respond locally if Gemini fails. |

## Emergency Fallback Plan

1. If Angular fails, show backend APIs and database rows.
2. If Gemini fails, start Ollama and use fallback.
3. If AI is slow, explain timeout handling and retry flow.
4. If PostgreSQL fails, fix `.env` values or temporarily set `USE_SQLITE=true` for local demo only.
5. If browser looks stale, hard refresh with `Ctrl+F5`.

## Terminal Setup

```powershell
cd D:\my-chatbot\a_project
python manage.py runserver
```

```powershell
cd D:\my-chatbot\chatbot-ui
npm start
```

Optional Ollama:

```powershell
ollama serve
ollama run mistral
```

## GitHub And ZIP Checklist

- Commit `.env.example`, not `.env`.
- Do not commit `node_modules/`.
- Do not commit `.angular/`.
- Do not commit `__pycache__/` or `*.pyc`.
- Do not commit `db.sqlite3` unless specifically required.
- Do not commit large demo videos.
- Include `README.md`.
- Include backend and frontend source folders.
- Include screenshots if available.
