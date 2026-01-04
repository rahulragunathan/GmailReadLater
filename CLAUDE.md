# CLAUDE.md

## Project Overview

Gmail Read Later App is a local Python Flask web application for browsing and managing Gmail emails through a hierarchical label-based interface. It runs entirely on localhost:5000 and never transmits data externally.

## Tech Stack

- **Backend**: Python 3.13+ with Flask 3.x
- **Gmail Integration**: Google API Python Client with OAuth 2.0
- **Frontend**: Jinja2 templates, vanilla JavaScript, CSS3
- **Environment**: Conda (recommended) or venv

## Quick Commands

```bash
# Run the app
python app.py

# Or use the startup script
./start_app.sh

# Install as macOS background service
./scripts/install-service.sh
./scripts/status.sh
./scripts/uninstall-service.sh
```

## Project Structure

```
├── app.py              # Flask routes and API endpoints
├── gmail_manager.py    # Core Gmail API operations, caching, retries
├── gmail_auth.py       # OAuth 2.0 authentication flow
├── config.py           # Environment-based configuration
├── exceptions.py       # Custom exception hierarchy
├── logger.py           # Logging module
├── templates/          # Jinja2 templates
├── static/
│   ├── css/style.css           # All styling
│   └── js/message-management.js # Client-side functionality
├── scripts/            # Service installation scripts (macOS)
└── docs/               # Documentation
```

## Key Files

| File | Purpose |
|------|---------|
| `app.py` | All HTTP routes, API endpoints, error handling |
| `gmail_manager.py` | Gmail API wrapper: fetching, parsing, labels, caching |
| `gmail_auth.py` | OAuth flow, credential storage, token refresh |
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
```

## Code Patterns

### API Response Format
All API endpoints return:
```json
{"success": true, "data": {...}}
{"success": false, "error": "message"}
```

### Decorators Used
- `@app.route()` - Flask routing
- `@api_handler()` - Standardized API response handling (app.py)
- `@retry_with_backoff()` - Exponential backoff for Gmail API calls (gmail_manager.py)

### Caching
Multi-level TTL-based caching in `gmail_manager.py`:
- `_message_cache` - Full message details
- `_summary_cache` - Message summaries (no body)
- `_label_details_cache` - Label counts (messagesTotal, messagesUnread)

Cache invalidation: Call `_invalidate_message_cache(message_id)` AND `_invalidate_label_counts_cache()` after any email modification.

### Error Handling
Custom exceptions in `exceptions.py` map to HTTP status codes:
- `ValidationError` → 400
- `AuthenticationError` → 401
- `NotFoundError` → 404
- `GmailAPIError` → 502

## Development Process
When making changes to the codebase:

1. **Make your code changes** - Edit the necessary files
2. **Format code** - Run Black formatter on all modified files:
   ```bash
   black *.py tests/*.py
   ```


## Important Notes

- **credentials.json** and **token.json** are git-ignored and user-specific
- Email HTML is sanitized with bleach to prevent XSS
- Labels use `/` delimiter for hierarchy (e.g., `Parent/Child/Grandchild`)
- The app uses `gmail.modify` OAuth scope (read + modify, no permanent delete)
- Delete operations move to Trash (recoverable), not permanent deletion

## Testing

No automated tests. Test manually via browser at http://127.0.0.1:5000

## Common Tasks

### Adding a new API endpoint
1. Add route in `app.py` with `@app.route()` and `@api_handler()` decorators
2. Return `{"success": True, "data": ...}` or raise an exception

### Adding Gmail functionality
1. Add method to `GmailManager` class in `gmail_manager.py`
2. Use `@retry_with_backoff()` decorator for API calls
3. Invalidate relevant caches after modifications

### Modifying email counts display
- Counts come from `_get_label_details()` in `gmail_manager.py`
- Hierarchy view renders counts in `templates/hierarchy.html`
