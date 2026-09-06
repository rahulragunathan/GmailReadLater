# Gmail Read Later App

A single-user Python web application for reading and managing Gmail through a
hierarchical label tree. Browse nested labels, keep a "Read Later" list, and
run bulk actions on many messages at once.

It runs locally for development and deploys to Google Cloud Run, where an
app-level auth gate restricts it to one Google account.

## Documentation

| Document | Description |
| ---------- | ------------- |
| [Gmail API Setup](docs/GMAIL_SETUP.md) | Google Cloud project, OAuth client, labels |
| [Architecture](docs/ARCHITECTURE.md) | System design, diagram, component overview |
| [Cloud Run Deployment](docs/CLOUD_RUN_DEPLOYMENT.md) | Deploying to GCP, auth gate, token storage |
| [Changelog](CHANGELOG.md) | What has shipped, by release |
| [Roadmap](docs/ROADMAP.md) | Open issues, enhancements, and questions |
| [UI Mockups](docs/MOCKUPS.md) | Screen-by-screen interface reference |

## Features

### Navigation and browsing

- **Hierarchical label browsing** — nested labels of any depth, with a
  breadcrumb trail.
- **Two browse modes** — Media Archive (hierarchical) or Read Later (flat).
- **Lazy loading** — a folder renders its first `MESSAGES_PER_PAGE` messages
  (100 by default) and fetches the rest as you scroll.
- **Random email picker** — opens a random message from the current list, and
  Back returns to the folder it came from.

### Email management

- **Read/unread indicators** — unread messages show a bold subject and a dot.
- **Auto-mark as read** — an open message is marked read after 3 seconds.
- **Read Later label** — add or remove it from a message.
- **Delete** — moves the message to Trash. Nothing is deleted permanently.

### Organization and filtering

- **Sort** by date, sender, or subject, ascending or descending.
- **Group by sender** into collapsible groups.
- **Multi-select** with checkboxes, and bulk mark read/unread, add or remove a
  label, or delete.

### Interface

- Server-rendered pages with vanilla JavaScript. No frontend build step.
- Responsive layout for desktop, tablet, and phone.
- Full HTML email rendering, sanitized with bleach.
- Installable as a PWA on macOS, Windows, and mobile.

## Prerequisites

- Python 3.13
- A Google account with Gmail
- A Google Cloud project with the Gmail API enabled (see
  [docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md))

## Gmail label structure

The app reads two label trees, named by `MEDIA_ARCHIVE_LABEL` and
`READ_LATER_LABEL` in `.env`.

**Media Archive** — nested labels, `/` separated, of any depth:

```text
Media Archive
├── Media Archive/Environment
│   ├── Media Archive/Environment/Inside Climate News
│   └── Media Archive/Environment/Grist
├── Media Archive/Things and People I Support
│   └── Media Archive/Things and People I Support/Patreon
└── Media Archive/Tech
    ├── Media Archive/Tech/Newsletters
    └── Media Archive/Tech/Blog Updates
```

**Read Later** — a single flat label for bookmarking.

## Installation

### 1. Get the code

```bash
git clone git@github.com:rahulragunathan/GmailReadLaterApp.git
cd GmailReadLaterApp
```

### 2. Create and activate a Python environment

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # tests and the black formatter
```

Activate the environment in every shell you run the app from. `.venv` is
git-ignored.

For the JavaScript test harness:

```bash
npm install
```

### 3. Create the OAuth client

The app uses the **web** OAuth flow with a redirect URI, so the client must be
a **Web application** client, not a Desktop one. Full walkthrough in
[docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md). In short:

1. [Google Cloud Console](https://console.cloud.google.com/) → create or
   select a project.
2. APIs & Services → Library → enable **Gmail API**.
3. APIs & Services → Credentials → Create Credentials → **OAuth client ID** →
   **Web application**.
4. Add these authorized redirect URIs:
   - `http://localhost:5000/oauth2callback`
   - `http://127.0.0.1:5000/oauth2callback`
5. Download the JSON and save it as `credentials.json` in the project root.

### 4. Configure the environment

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Paste the output into `.env` as `FLASK_SECRET_KEY`, then set the label names:

```dotenv
FLASK_SECRET_KEY=<the generated key>
FLASK_DEBUG=True
MEDIA_ARCHIVE_LABEL=Media Archive
READ_LATER_LABEL=Read Later
APP_LOG_LEVEL=INFO
GMAIL_API_TIMEOUT=60
GMAIL_MAX_RETRIES=5
GMAIL_CACHE_TTL=300
MESSAGES_PER_PAGE=100
```

`HOST`, `PORT`, `APP_BASE_URL`, `SECURE_COOKIES`, `ALLOWED_USER_EMAIL`,
`CREDENTIALS_FILE`, and `TOKEN_GCS_BUCKET` are deployment settings. Leave them
unset locally; see [docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md).

## Usage

With the environment activated, start the app:

```bash
python app.py
```

Open <http://127.0.0.1:5000>. On the first visit you are sent to Google to
sign in and grant the `gmail.modify` scope. The app is unverified, so Google
shows a warning: choose **Advanced** → **Go to Gmail Read Later App
(unsafe)**. The token is then written to `token.json` and refreshed
automatically.

`./start_app.sh` does the same after checking `credentials.json` and `.env`.
It runs against whatever environment is active, so activate one first.

### Check it works

- The home page offers two browse options.
- **Browse Read Later** lists the messages carrying that label.
- Opening a message renders it and marks it read after 3 seconds.
- Mark as Read/Unread, the Read Later toggle, and Delete all respond.

If a folder is empty, the label names in `.env` must match Gmail exactly,
including case and spacing.

### Home page

Choose a browse mode: **Media Archive** for the hierarchy, **Read Later** for
the flat list.

### Folder view

Sub-folders appear first with their message counts, then the messages at that
level. The controls above the list are:

- **Sort** — date, sender, or subject; the arrow reverses the order.
- **Group by Sender** — collapsible groups, expanded by default.
- **Random** — open a random message from this list.
- **Select** — turn on checkboxes, with Select All and Deselect All.

With messages selected, a bar at the bottom offers Mark as Read, Mark as
Unread, Add to Read Later, Remove from Read Later, and Delete.

### Message view

The message renders as sanitized HTML and is marked read after 3 seconds. The
buttons toggle read/unread, toggle Read Later, and delete to Trash.

## Install as a desktop app (PWA)

1. Start the app and open <http://127.0.0.1:5000> in Chrome or Edge.
2. Click the install icon in the address bar, or Menu → "Install Gmail Read
   Later".
3. The app appears in your Dock or Start Menu as a standalone window.

Icons live in `static/icons/`. To regenerate every size from the source
artwork (`static/icons/gmail-read-later-full.png`), run
`python docs/make_icons.py`; it pads each icon into the maskable
safe zone so launchers that crop to a circle do not clip it.
`static/icons/ICONS_NEEDED.md` lists the sizes the manifest expects.

## Project structure

```text
GmailReadLaterApp/
├── app.py                 # Flask routes, API endpoints, OAuth routes, auth gate
├── gmail_auth.py          # Web OAuth 2.0 flow, credential storage, token refresh
├── gmail_manager.py       # Gmail API access: batching, caching, retries, sanitizing
├── token_store.py         # Token persistence: local file (dev) or GCS (Cloud Run)
├── config.py              # Environment-based configuration
├── exceptions.py          # Custom exception hierarchy
├── logger.py              # Logging to stdout
├── Dockerfile             # Cloud Run container (gunicorn)
├── start_app.sh           # Local start script
├── requirements.txt       # Runtime dependencies
├── requirements-dev.txt   # Test and formatting dependencies
├── package.json           # vitest + jsdom for the JS tests
├── pytest.ini             # pytest configuration
├── vitest.config.js       # vitest configuration
├── .env.example           # Example environment configuration
├── .github/               # dependabot.yml: grouped weekly dependency PRs
├── templates/             # Jinja2 templates (base, index, hierarchy, message, ...)
├── static/
│   ├── manifest.json      # PWA manifest
│   ├── css/style.css      # All styling
│   ├── js/                # message-management.js (selection mode, bulk
│   │                      # actions, sorting, grouping), message-frame.js
│   │                      # (iframe sizing), message-status.js (message
│   │                      # page read/Read-Later state)
│   └── icons/             # PWA icons
├── tests/                 # pytest suite (Gmail API faked at the HTTP boundary)
│   └── js/                # vitest suite (jsdom)
├── CHANGELOG.md           # Release history
└── docs/                  # Architecture, roadmap, setup and deployment guides
```

`credentials.json` and `token.json` are created by you and by the OAuth flow.
Both are git-ignored.

## Routes

### Pages

- `GET /` — home page with the two browse options
- `GET /browse/<browse_type>` — `media-archive` or `read-later`
- `GET /hierarchy/<label_path>` — folder view for a label path
- `GET /message/<message_id>` — a single message

### Authentication

- `GET /authorize` — start the OAuth flow
- `GET /oauth2callback` — Google's callback; verifies the account, then stores
  the token
- `POST /logout` — clear this session
- `POST /logout-all` — bump the session epoch, invalidating every device

### API — single message

- `POST /api/mark-read/<message_id>`
- `POST /api/mark-unread/<message_id>`
- `POST /api/add-read-later/<message_id>`
- `POST /api/remove-read-later/<message_id>`
- `POST /api/delete/<message_id>` — moves to Trash
- `GET  /api/message/<message_id>/status` — read state and labels

### API — bulk

- `POST /api/bulk/mark-read`
- `POST /api/bulk/mark-unread`
- `POST /api/bulk/add-label`
- `POST /api/bulk/remove-label`
- `POST /api/bulk/delete` — moves to Trash

### API — paging

- `GET /api/hierarchy/<label_path>/messages` — the next page of messages, used
  by lazy loading

Every API endpoint answers `{"success": true, "data": ...}` or
`{"success": false, "error": "..."}`.

## Testing

```bash
pytest                  # Python: Flask routes, GmailManager, the sanitizer
npm test                # JavaScript: vitest + jsdom
```

The Gmail API is faked at the HTTP boundary, so tests exercise the real client
library with no network access. Format Python with `black` before committing.

## Troubleshooting

**"credentials.json not found"** — download the OAuth client JSON from the
Cloud Console and save it in the project root.

**"redirect_uri_mismatch"** — the OAuth client is a Desktop client, or the
callback URL is not registered. Create a Web application client and add both
`http://localhost:5000/oauth2callback` and
`http://127.0.0.1:5000/oauth2callback`.

**No folders or messages** — the labels in `.env` must match the label names in
Gmail exactly, including case and spacing.

**Port 5000 already in use** — macOS AirPlay Receiver also uses port 5000.
Turn it off, or run on another port:

```bash
PORT=8000 python app.py
```

The OAuth redirect URI is derived from the request host, so a new port needs
its own `/oauth2callback` entry in the OAuth client.

**Authentication problems** — delete `token.json` and start again.

**Bulk actions partly failing** — the app reports how many succeeded and how
many failed. A single bad message id no longer fails the whole batch; check
Gmail quota if failures persist.

## Security

- OAuth 2.0 with the `gmail.modify` scope: read and modify only. The app
  cannot delete permanently, and deletes always go to Trash.
- Email HTML is sanitized with bleach and rendered inside a sandboxed iframe,
  so a message's CSS cannot reach the rest of the page. `<script>` is stripped
  and the sandbox runs no JavaScript. Links open in a new tab.
- CSRF tokens on every POST, a Content-Security-Policy with a per-request
  script nonce, and `X-Frame-Options`, `nosniff` and `Referrer-Policy` headers
  on every response.
- Deployed, `ALLOWED_USER_EMAIL` gates every route to one Google account, and
  the OAuth callback checks which account authorized before it saves a token.
- `credentials.json`, `token.json` and `.env` are git-ignored. Never commit
  them.

Running locally, your mail never leaves your machine. Deployed to Cloud Run,
messages pass through your own GCP project and the OAuth token is stored in
your own GCS bucket.

## License

MIT. See [LICENSE](LICENSE).
