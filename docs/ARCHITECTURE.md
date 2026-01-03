# Architecture Overview

This document describes the architecture and design of the Gmail Read Later App.

## System Overview

The Gmail Read Later App is a local Python web application that provides a modern interface for browsing and managing Gmail emails. It uses OAuth 2.0 for secure authentication and the Gmail API for all email operations.

```
┌─────────────────────────────────────────────────────────────────┐
│                         Browser (Client)                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   HTML/CSS  │  │ JavaScript  │  │    Session Storage      │  │
│  │  Templates  │  │   Modules   │  │  (Navigation Context)   │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ HTTP (localhost:5000)
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Flask Application                           │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   app.py    │  │   Config    │  │      Exceptions         │  │
│  │  (Routes)   │  │  (Settings) │  │  (Error Handling)       │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │ GmailAuth   │  │GmailManager │  │       Logger            │  │
│  │  (OAuth)    │  │ (API Ops)   │  │     (Logging)           │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ HTTPS (OAuth 2.0)
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        Gmail API                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Labels    │  │  Messages   │  │       Users             │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## Component Architecture

### Backend Components

#### 1. app.py - Flask Application (Entry Point)

The main Flask application handles HTTP routing and request processing.

**Responsibilities:**
- Define all HTTP routes (pages and API endpoints)
- Initialize Gmail service on first request
- Handle error responses with standardized JSON format
- Render Jinja2 templates for page routes

**Key Patterns:**
- Lazy initialization of Gmail service
- Decorator-based API error handling (`@api_handler`)
- Standardized API response format

```python
# API Response Format
{
    "success": true/false,
    "data": {...},        # On success
    "error": "message"    # On failure
}
```

#### 2. gmail_auth.py - Authentication Module

Handles OAuth 2.0 authentication with Google's Gmail API.

**Responsibilities:**
- Load/save credentials from/to JSON file
- Initiate OAuth flow for new users
- Refresh expired access tokens
- Build authenticated Gmail API service

**Flow:**
```
Start → Load token.json → Valid? → Return service
                            ↓ No
                      Expired with refresh token?
                            ↓ Yes          ↓ No
                      Refresh token    OAuth flow (browser)
                            ↓                  ↓
                      Save token.json ←────────┘
                            ↓
                      Return service
```

#### 3. gmail_manager.py - Gmail Operations

Core module for all Gmail API interactions.

**Components:**

| Component | Purpose |
|-----------|---------|
| `GmailManager` | Main class for Gmail operations |
| `CacheStore` | Generic TTL-based cache |
| `retry_with_backoff` | Retry decorator with exponential backoff |
| `sanitize_html` | XSS prevention for email content |

**Caching Strategy:**
```
┌─────────────────────────────────────────────────────┐
│                   Cache Layers                       │
├─────────────────────────────────────────────────────┤
│  Labels Cache         │ Simple dict, no TTL         │
│  Label Map Cache      │ ID → Name mapping           │
├─────────────────────────────────────────────────────┤
│  Message Cache        │ CacheStore with TTL         │
│  Summary Cache        │ CacheStore with TTL         │
│  Label Details Cache  │ CacheStore with TTL         │
└─────────────────────────────────────────────────────┘
```

**Retry Strategy:**
- Retries on: SSL errors, timeouts, connection errors, 5xx errors, 429 (rate limit)
- No retry on: 4xx client errors (except 429)
- Exponential backoff: 1s → 2s → 4s → ...

#### 4. config.py - Configuration Management

Centralizes all configuration from environment variables.

**Configuration Categories:**
- Flask settings (debug mode, secret key, port)
- Gmail labels (Media Archive, Read Later)
- API settings (timeout, retries, cache TTL)
- Logging level

**Security:**
- Secret key required in production
- Default secret key only allowed in debug mode

#### 5. exceptions.py - Error Handling

Defines application-specific exceptions with HTTP status codes.

**Exception Hierarchy:**
```
GmailAppError (500)
├── ValidationError (400)
├── AuthenticationError (401)
├── NotFoundError (404)
└── GmailAPIError (502)
```

#### 6. logger.py - Logging Module

Provides configured logging for all modules.

**Features:**
- Configurable via APP_LOG_LEVEL environment variable
- Standardized format with timestamps
- Per-module logger instances

### Frontend Components

#### Templates (Jinja2)

| Template | Purpose |
|----------|---------|
| `base.html` | Base template with navigation, loading overlay |
| `index.html` | Home page with browse options |
| `hierarchy.html` | Hierarchical label navigation |
| `message.html` | Individual email view |
| `macros.html` | Reusable components (message cards) |
| `error.html` | Error display page |

#### Static Assets

**CSS (`static/css/style.css`):**
- CSS custom properties for theming
- Responsive design (desktop, tablet, mobile)
- Component styles (cards, buttons, navigation)

**JavaScript (`static/js/message-management.js`):**
- Selection mode and bulk operations
- Sorting and grouping functionality
- Sender filtering with dropdown
- Navigation context persistence

## Data Flow

### Page Load Flow

```
Browser Request
      │
      ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Flask      │────▶│ GmailManager │────▶│  Gmail API  │
│  Route      │     │  (cached?)   │     │             │
└─────────────┘     └──────────────┘     └─────────────┘
      │                    │
      ▼                    ▼
┌─────────────┐     ┌──────────────┐
│   Jinja2    │◀────│   Data       │
│  Template   │     │  (messages)  │
└─────────────┘     └──────────────┘
      │
      ▼
   HTML Response
```

### API Call Flow

```
JavaScript Fetch
      │
      ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Flask API  │────▶│ GmailManager │────▶│  Gmail API  │
│  Endpoint   │     │  (modify)    │     │             │
└─────────────┘     └──────────────┘     └─────────────┘
      │                    │
      ▼                    ▼
┌─────────────┐     ┌──────────────┐
│   JSON      │◀────│   Result     │
│  Response   │     │  (success)   │
└─────────────┘     └──────────────┘
      │
      ▼
   UI Update
```

## API Design

### RESTful Conventions

**Page Routes (GET):**
- Return HTML pages
- Use template rendering

**API Routes:**
- Use `/api/` prefix
- Return JSON responses
- POST for modifications
- GET for status queries

### Bulk Operations

Bulk operations accept arrays of message IDs and return detailed results:

```json
{
    "success": true,
    "data": {
        "results": {
            "msg1": true,
            "msg2": true,
            "msg3": false
        },
        "summary": {
            "total": 3,
            "succeeded": 2,
            "failed": 1
        }
    }
}
```

## Security Considerations

### Authentication
- OAuth 2.0 with minimal scopes (`gmail.modify`)
- Credentials stored locally (never transmitted)
- Automatic token refresh

### Input Validation
- All API inputs validated before processing
- Bulk operation limits (max 100 messages)
- Type checking for all parameters

### Output Sanitization
- HTML email content sanitized with bleach
- Style/script tags completely removed
- Allowed tags whitelist

### Local Execution
- Runs on localhost only (127.0.0.1)
- No external data transmission
- No tracking or analytics

## Performance Optimizations

### Caching
- Label information cached per request
- Message details and summaries cached with TTL
- Cache invalidation on modifications

### Lazy Loading
- Gmail service initialized on first request
- Messages fetched on demand

### Metadata-Only Fetches
- List views use `format='metadata'` (no body)
- Significantly faster than full message fetches

### Pagination
- Gmail API pagination supported
- Configurable max results

## Error Handling Strategy

### Backend
1. Try operation
2. Catch specific exception types
3. Log error with context
4. Return appropriate HTTP status and message

### Frontend
1. Check response success flag
2. Display error message if failed
3. Update UI on success
4. Maintain selection state on partial failures

## Module Dependencies

```
app.py
├── gmail_auth.py
│   └── logger.py
├── gmail_manager.py
│   └── logger.py
├── config.py
├── exceptions.py
└── logger.py
```

## File Structure

```
GmailReadLaterApp/
├── app.py                 # Flask application
├── gmail_auth.py          # OAuth authentication
├── gmail_manager.py       # Gmail API operations
├── config.py              # Configuration management
├── exceptions.py          # Custom exceptions
├── logger.py              # Logging setup
├── requirements.txt       # Python dependencies
├── .env                   # Environment configuration
├── .env.example           # Example environment config
├── credentials.json       # OAuth credentials (user-provided)
├── token.json             # OAuth tokens (auto-generated)
├── templates/
│   ├── base.html          # Base template
│   ├── index.html         # Home page
│   ├── hierarchy.html     # Label navigation
│   ├── message.html       # Email view
│   ├── macros.html        # Reusable components
│   └── error.html         # Error page
├── static/
│   ├── css/
│   │   └── style.css      # All styles
│   └── js/
│       └── message-management.js  # Frontend logic
└── docs/                  # Documentation
    ├── ARCHITECTURE.md    # This file
    ├── GMAIL_SETUP.md     # Gmail API setup guide
    ├── QUICKSTART.md      # Quick start guide
    ├── CONDA_SETUP.md     # Conda environment setup
    └── MOCKUPS.md         # UI mockups
```

## Design Decisions

### Why Flask?
- Lightweight and simple
- Perfect for local applications
- Jinja2 templates for server-side rendering
- Easy to extend with additional routes

### Why Server-Side Rendering?
- Simpler architecture
- No separate build step
- Works without JavaScript (basic functionality)
- Faster initial page load

### Why Local-Only?
- Maximum security (no data leaves device)
- No hosting costs
- No network latency
- Full control over data

### Why JSON Token Storage?
- Human-readable for debugging
- Standard format
- Compatible with Google's client libraries
- Easy to manually verify contents

## Future Considerations

### Potential Enhancements
- Dark mode support
- Keyboard shortcuts
- Email search functionality
- Custom label management
- Email composition

### Scalability Notes
- Current architecture suitable for personal use
- For multi-user: would need database, user sessions
- For deployment: would need HTTPS, proper secrets management
