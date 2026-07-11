# CLAUDE.md

## Project Overview

Gmail Read Later App is a Python Flask web application for browsing and managing Gmail emails through a hierarchical label-based interface. It runs on localhost:5000 for development and deploys to Cloud Run (gunicorn container, app-level auth gate, token in GCS) — see docs/cloud-run-deployment.md.

## Tech Stack

- **Backend**: Python 3.13+ with Flask 3.x
- **Gmail Integration**: Google API Python Client with OAuth 2.0
- **Frontend**: Jinja2 templates, vanilla JavaScript, CSS3
- **Environment**: venv (`python3 -m venv .venv`)

## Quick Commands

```bash
# Run the app
python app.py

# Or use the startup script (creates .venv and installs deps if needed)
./start_app.sh
```

## Project Structure

```
├── app.py              # Flask routes and API endpoints
├── gmail_manager.py    # Core Gmail API operations, caching, retries
├── gmail_auth.py       # OAuth 2.0 authentication flow
├── token_store.py      # Token persistence: local file (dev) or GCS (Cloud Run)
├── Dockerfile          # Cloud Run container (gunicorn)
├── config.py           # Environment-based configuration
├── exceptions.py       # Custom exception hierarchy
├── logger.py           # Logging module
├── templates/          # Jinja2 templates
├── static/
│   ├── css/style.css           # All styling
│   └── js/message-management.js # Client-side functionality
├── tests/              # pytest suite (Gmail API faked at HTTP boundary)
├── ARCHITECTURE.md     # System architecture + diagram
├── ROADMAP.md          # Planned phases, enhancements, known issues
└── docs/               # Documentation + diagram source
```

## Key Files

| File | Purpose |
|------|---------|
| `app.py` | All HTTP routes, API endpoints, OAuth routes, error handling |
| `gmail_manager.py` | Gmail API wrapper: fetching, parsing, labels, caching |
| `gmail_auth.py` | Web-based OAuth flow with dynamic redirect URIs, credential storage, token refresh |
| `config.py` | Loads and validates environment variables |
| `message-management.js` | Selection mode, bulk ops, sorting, UI interactions |

## Environment Variables

Create `.env` from `.env.example`:

```
FLASK_SECRET_KEY=your-secret-key
FLASK_DEBUG=True
MEDIA_ARCHIVE_LABEL=Media Archive
READ_LATER_LABEL=Read Later
APP_LOG_LEVEL=INFO
GMAIL_API_TIMEOUT=60
GMAIL_MAX_RETRIES=5
GMAIL_CACHE_TTL=300
MESSAGES_PER_PAGE=100
```

Deployment-only variables (set on Cloud Run, not in local `.env`): `HOST`, `PORT`, `APP_BASE_URL` (drives the OAuth redirect URI), `SECURE_COOKIES`, `ALLOWED_USER_EMAIL` (enables the auth gate), `CREDENTIALS_FILE` (Secret Manager mount path), `TOKEN_GCS_BUCKET` (switches token storage from local file to GCS).

## Code Patterns

### API Response Format
All API endpoints return:
```json
{"success": true, "data": {...}}
{"success": false, "error": "message"}
```

### Security
- **CSRF Protection**: Flask-WTF with session-based tokens (no expiration)
- **XSS Prevention**: email HTML sanitized with bleach in `gmail_manager.py` (`sanitize_html`); `<style>`/`<script>` blocks stripped, and inline `style=` attributes are sanitized (not dropped) via a `bleach[css]` `CSSSanitizer` so safe newsletter styling survives
- **HTML Escaping**: `escapeHtml()` function in JavaScript for user content
- **Auth gate** (deployed only): with `ALLOWED_USER_EMAIL` set, a `before_request` hook requires a session authenticated as that account on every route except `/authorize`, `/oauth2callback`, `/logout`, and static files; the OAuth callback verifies which account was authorized *before* saving the token, validates OAuth `state` against the session (login-CSRF), and rotates the session on login
- **Session lifecycle**: cookies are HttpOnly + SameSite=Lax (+ Secure when deployed) with a 7-day `PERMANENT_SESSION_LIFETIME`; on successful sign-in `session.clear()` rotates the session (drops any pre-login/attacker-seeded keys → fresh signed cookie, defeats fixation); `POST /logout` clears the session
- **Login-notification log**: successful sign-in emits a structured `login-event` line (authenticated_user, ip via ProxyFix'd `remote_addr`, user_agent) — a Cloud Monitoring log-based alert matches the `login-event` marker and emails the owner on every login
- **Response headers**: `add_header` sets CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy` on every response. CSP `script-src` uses a per-request nonce (`csp_nonce()` on `flask.g`, exposed to templates via context processor; no `'unsafe-inline'` for scripts), so only our own nonced inline `<script>` blocks run — no page uses inline `on*=` handlers. `style-src` keeps `'unsafe-inline'` because sanitized email bodies carry inline styles.
- **Generic errors**: `@api_handler` / `@page_handler` log internal exception detail but return generic messages to the client
- **Thread-safe Gmail transport**: every `HttpRequest` gets a fresh `AuthorizedHttp` via `requestBuilder` (httplib2 is not thread-safe under gunicorn threads); token refreshes are lock-serialized and written back to the token store via `_wrap_credentials_refresh`

### Decorators Used
- `@app.route()` - Flask routing
- `@api_handler` - Standardized API error handling and Gmail initialization (JSON routes)
- `@page_handler` - Gmail init + error handling for HTML page routes (redirects to `/authorize` when auth is needed, generic error page otherwise)
- `@retry_with_backoff()` - Exponential backoff for transient failures (5xx, 429, network errors)

### Caching
Multi-level TTL-based caching via `CacheStore` class in `gmail_manager.py`:
- `_message_cache` - Full message details
- `_summary_cache` - Message summaries (metadata only, no body)
- `_label_details_cache` - Label counts (messagesTotal, messagesUnread)

Cache invalidation: Call `_invalidate_caches(message_id, clear_label_counts=True)` after any email modification. Single-message operations handle this via the `_modify_message()` wrapper; bulk operations (`bulk_modify()`, `bulk_delete_messages()`) invalidate per-message caches and clear label counts **once** after the whole operation.

### Gmail API Batching
Multi-item reads go through the Gmail batch HTTP endpoint instead of one request per item:
- `_execute_batch(keyed_requests)` executes up to `BATCH_CHUNK_SIZE` (10 — Gmail runs batch items concurrently and caps per-user concurrency) requests per HTTP round-trip, returning per-item `(response, exception)` pairs; a failed item never fails the batch. `_batched_fetch()` re-batches per-item 429/5xx failures with backoff before degrading.
- `get_message_summaries()` and `_get_label_details_many()` batch their cache misses this way.
- Bulk label changes use the native `users().messages().batchModify()` API (single call, up to 1000 ids). Bulk trash sends individual `trash()` calls through the batch endpoint (Gmail has no bulk trash; `batchDelete` is permanent deletion and must never be used).

Automatic cleanup: `CacheStore` removes expired entries every 10 set operations.

### Error Handling
Custom exceptions in `exceptions.py` map to HTTP status codes:
- `ValidationError` → 400
- `AuthenticationError` → 401
- `NotFoundError` → 404
- `GmailAPIError` → 502

### JavaScript Architecture
`message-management.js` uses IIFE module pattern:
- Private state encapsulated in `MessageManager` closure
- Public API: `initialize()`, `callApi()`, `getCSRFToken()`
- Global aliases for template compatibility: `initializeMessageManagement()`, `callApi()`, `getCSRFToken()`

## Development Process
When making changes to the codebase:

1. **Make your code changes** - Edit the necessary files
2. **Format code** - Run Black formatter on all modified files:
   ```bash
   black *.py tests/*.py
   ```
3. Update the docstrings and documentation for the application. 


## Important Notes

- **credentials.json** and **token.json** are git-ignored and user-specific
- Email HTML is sanitized with bleach to prevent XSS
- Labels use `/` delimiter for hierarchy (e.g., `Parent/Child/Grandchild`)
- The app uses `gmail.modify` OAuth scope (read + modify, no permanent delete)
- Delete operations move to Trash (recoverable), not permanent deletion

## Testing

Python tests live in `tests/` and run with pytest; client-side JS tests live
in `tests/js/` and run with vitest:

```bash
.venv/bin/pytest        # Python (Flask routes, GmailManager, sanitizer)
npm test                # JavaScript (vitest + jsdom); npm install first
```

- Development follows strict TDD: write a failing test before any production code change.
- The Gmail API is faked at the HTTP boundary (`HttpMockSequence` + static discovery in `tests/conftest.py`), so tests exercise the real client-library code paths with no network access.
- Flask route tests inject `FakeGmailManager` (see `tests/conftest.py`); CSRF is disabled in test config.
- **JS tests** (`tests/js/`, `vitest.config.js`): `message-management.js` is a classic IIFE script (no ES exports), so tests load it via `readFileSync` + `new Function` into a jsdom DOM and drive the public `initializeMessageManagement()` API. `node_modules/` is gitignored; `package.json` pins vitest + jsdom.
- Dev dependencies: `pip install -r requirements-dev.txt` (Python); `npm install` (JS).

Manual browser verification at http://127.0.0.1:5000 remains the end-to-end check before each phase is committed.

## OAuth Routes

- `GET /authorize` - Initiates OAuth flow with dynamic redirect URI (based on `request.host`)
- `GET /oauth2callback` - Handles Google's OAuth callback

## Common Tasks

### Adding a new API endpoint
1. Add route in `app.py` with `@app.route()` and `@api_handler()` decorators
2. Return `{"success": True, "data": ...}` or raise an exception

### Adding Gmail functionality
1. Add method to `GmailManager` class in `gmail_manager.py`
2. Use `@retry_with_backoff()` decorator for API calls; for multi-item reads, batch cache misses through `_execute_batch()` in `BATCH_CHUNK_SIZE` chunks
3. For single-message modifications, use `_modify_message()` wrapper which handles cache invalidation automatically; for bulk modifications use `bulk_modify()` (batchModify) or `bulk_delete_messages()` (trash via batch endpoint)
4. For read-only operations, cache results using the appropriate `CacheStore`

### Modifying email counts display
- Counts come from `_get_label_details_many()` in `gmail_manager.py` (batched, cached)
- Hierarchy view renders counts in `templates/hierarchy.html`
