# Gmail Read Later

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
| [Deploy to Cloud Run](#deploy-to-cloud-run) | First deploy and redeploys with `scripts/deploy.sh` |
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

- Python 3.14
- A Google account with Gmail
- A Google Cloud project set up in Google Auth Platform Personal mode (see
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
git clone git@github.com:rahulragunathan/GmailReadLater.git
cd GmailReadLater
```

### 2. Create and activate a Python environment

Dependencies are managed with [uv](https://docs.astral.sh/uv/). Install it,
then:

```bash
uv sync                            # creates .venv, installs app + dev tools
source .venv/bin/activate          # Windows: .venv\Scripts\activate
```

`uv sync` installs exactly the versions in `uv.lock`, including every
indirect dependency, and checks each package's hash. Activate the environment
in every shell you run the app from, or prefix commands with `uv run`. `.venv`
is git-ignored.

To add or upgrade a package, use `uv add <package>` (`uv add --dev` for a
test or formatting tool) or `uv lock --upgrade-package <package>`, then
commit `pyproject.toml` and `uv.lock` together.

For the JavaScript test harness:

```bash
npm install
```

It needs Node 22.22.2 or later in the 22 line, 24.15.0 or later in the 24
line, or Node 26 and above.

### 3. Create the OAuth client

The app uses the **web** OAuth flow with a redirect URI, so the client must be
a **Web application** client, not a Desktop one. Full walkthrough in
[docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md). In short:

1. Signed in as the mailbox owner, create the project through
   [Google Auth Platform → Personal](https://console.cloud.google.com/auth/overview/personal).
   Only that account can then sign in to the app.
2. APIs & Services → Library → enable **Gmail API** (the deploy script does
   this for you on Cloud Run).
3. Google Auth Platform → Clients → **Create client** → **Web application**.
4. Add these authorized redirect URIs:
   - `http://localhost:5000/oauth2callback`
   - `http://127.0.0.1:5000/oauth2callback`
   - `https://readlater.<your-domain>/oauth2callback`, if you will deploy
5. Download the JSON into the project root and keep Google's file name,
   `client_secret_<id>.apps.googleusercontent.com.json`. Keep only one such
   file there.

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

`HOST`, `APP_BASE_URL`, `SECURE_COOKIES`, `ALLOWED_USER_EMAIL`,
`CREDENTIALS_FILE`, and `TOKEN_GCS_BUCKET` are deployment settings. Leave them
unset locally; see [Deploy to Cloud Run](#deploy-to-cloud-run). `PORT` is the
one you may change locally (see [Troubleshooting](#troubleshooting)). The app
refuses to start without `ALLOWED_USER_EMAIL` when any setting says it is
internet-facing, and refuses `FLASK_DEBUG` on a `HOST` other than loopback.

## Usage

With the environment activated, start the app:

```bash
python app.py
```

Open <http://127.0.0.1:5000>. On the first visit you are sent to Google to
sign in and grant the `gmail.modify` scope. The token is then written to
`token.json` and refreshed automatically.

`./start_app.sh` does the same after checking `.env`.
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
safe zone so launchers that crop to a circle do not clip it. The sizes it
writes are the ones `static/manifest.json` declares.

## Deploy to Cloud Run

`scripts/deploy.sh` builds the whole deployment and is safe to re-run: each
step reads what the project already has and changes only what is missing.
One run enables the needed Google APIs and turns off the rest. It creates the
runtime and build service accounts, the token bucket and the secrets,
deploys the service, then creates the login alert. How the pieces fit together is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#deployment).

### You need

- The Personal-mode project, Web OAuth client and downloaded
  `client_secret_*.json` from [docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md),
  with billing turned on.
- The gcloud CLI, signed in as the project's creator (`gcloud auth login`).
  The script names the project on every call and never changes your gcloud
  defaults.

### First deploy

```bash
cp deploy.env.example deploy.env    # then fill in the values
scripts/deploy.sh --dry-run         # prints every change, makes none
scripts/deploy.sh                   # asks before turning APIs off
```

`--yes` skips the question. The API allowlist is
`scripts/required-apis.txt`; add `EXTRA_KEEP_APIS` to `deploy.env` to keep
others. An API Google refuses to turn off, because another API depends on
it, is reported as skipped.

Then point your domain at the service. The first time, add the DNS record
the command prints (a `CNAME` to `ghs.googlehosted.com.`). Use your
`SERVICE_NAME` and `GCP_REGION` if you changed them from the defaults:

```bash
gcloud beta run domain-mappings create --service=gmail-read-later \
    --domain=readlater.<your-domain> --region=us-central1 --project=<project-id>
```

To move a domain that is mapped in another project, add `--force-override`
to the same command. The DNS record stays as it is.

The login alert is defined in `scripts/login-alert.json`. Every sign-in
logs a `login-event` line, but the alert emails you at most once every five
minutes, and each alert closes itself after an hour,
because a sign-in is an event, not a condition that clears.

### Check the deployment

1. Open `https://readlater.<your-domain>` on your phone, sign in, and browse a
   folder.
2. `curl -i https://readlater.<your-domain>/api/message/x/status` without a
   session returns 401.
3. Force a new revision (update any env var; a re-run of the script with no
   change may reuse the current one), check that
   `gcloud run services describe` names the new revision as serving, and
   reload the app: no new sign-in, because the session cookie and the stored token
   both survive.
4. Within a few minutes of the sign-in, the login alert email arrives. A
   second sign-in within five minutes sends no second email. If none
   arrives, check the notification channel is verified.

### Redeploy

Re-run `scripts/deploy.sh` from a **clean checkout of `main`**: a source
deploy uploads the working folder, not the tag. Then load the site and read
the footer. It must show the version you just tagged.

### Replace the OAuth client

Tokens belong to the client that issued them, so a new client means a new
sign-in:

1. Download the new `client_secret_*.json` and delete the old file.
2. `gcloud secrets versions add gmail-oauth-client --data-file=<new file> --project=<project-id>`
3. `gcloud storage rm gs://<project-id>-token/token.json --project=<project-id>`.
   Do this before the redeploy: a running instance keeps the old credentials
   in memory until it stops.
4. Re-run `scripts/deploy.sh`, which starts a fresh revision, then sign in
   again. The app must send you to Google's consent screen; if it does not,
   an old instance is still serving.

## Project structure

```text
GmailReadLater/
├── app.py                 # Flask routes, API endpoints, OAuth routes, auth gate
├── gmail_auth.py          # Web OAuth 2.0 flow, credential storage, token refresh
├── gmail_manager.py       # Gmail API access: batching, caching, retries, sanitizing
├── token_store.py         # Token persistence: local file (dev) or GCS (Cloud Run)
├── config.py              # Environment-based configuration
├── exceptions.py          # Custom exception hierarchy
├── logger.py              # Logging to stdout
├── Dockerfile             # Cloud Run container (gunicorn)
├── start_app.sh           # Local start script
├── scripts/               # deploy.sh, required-apis.txt, login-alert.json
├── deploy.env.example     # Settings template for scripts/deploy.sh
├── .gcloudignore          # What a source deploy uploads
├── pyproject.toml         # Dependencies: runtime, and the dev group
├── uv.lock                # Every package pinned with its hash
├── package.json           # vitest + jsdom for the JS tests
├── pytest.ini             # pytest configuration
├── vitest.config.js       # vitest configuration
├── .env.example           # Example environment configuration
├── .github/               # dependabot.yml (grouped weekly dependency PRs),
│                          # workflows/ci.yml (tests on every pull request)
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
└── docs/                  # Architecture, roadmap, setup and UI mockups
```

The `client_secret_*.json` file and `token.json` come from you and from the
OAuth flow. Both are git-ignored.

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
library with no network access, and neither suite needs a `.env`. Format
Python with `black` before committing. CI runs both suites, `black --check`
and a container build on every pull request and every push to `main`.

## Troubleshooting

**"no client_secret_*.json" or "several client_secret_*.json"** — keep exactly
one downloaded OAuth client file in the project root.

**`client_user_mismatch`** — you signed in with an account other than the one
that created the Personal-mode project. Only that account can use the app.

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

**"Rate limit quota exceeded. Wait a minute and try again."** — Gmail limits
each user to 6,000 query-cost units a minute, and a folder page that is not
cached costs about 500. The app backs off and retries a few times, over about
7 seconds, before it shows this message. Wait a minute and reload.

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
  The app refuses to start without it when its settings say it is public.
- Deployed, the app runs as its own service account, which can read only its
  three secrets and its token bucket.
- The `client_secret_*.json` file, `token.json`, `.env` and `deploy.env` are
  git-ignored, and `.gcloudignore` keeps them out of a source deploy. Never
  commit them.

Running locally, your mail never leaves your machine. Deployed to Cloud Run,
messages pass through your own GCP project and the OAuth token is stored in
your own GCS bucket.

## License

MIT. See [LICENSE](LICENSE).
