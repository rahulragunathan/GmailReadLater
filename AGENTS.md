# AGENTS.md

## Project Overview

Gmail Read Later is a Python Flask web application for browsing and managing Gmail emails through a hierarchical label-based interface. It runs on localhost:5000 for development and deploys to Cloud Run (gunicorn container, app-level auth gate, token in GCS) in a Google Auth Platform Personal-mode project, through `scripts/deploy.sh` — see the README's "Deploy to Cloud Run" section.

## Tech Stack

- **Backend**: Python 3.14+ with Flask 3.x
- **Gmail Integration**: Google API Python Client with OAuth 2.0
- **Frontend**: Jinja2 templates, vanilla JavaScript, CSS3
- **Environment**: uv; `pyproject.toml` lists the dependencies and `uv.lock`
  pins all of them with hashes. A virtualenv at `.venv`, git-ignored,
  activated before any command below

## Quick Commands

```bash
# Activate the environment first, in every shell
source .venv/bin/activate

# Run the app
python app.py

# Or the start script, which checks .env, then runs
# `python app.py`. It does nothing with .venv — it expects an active one.
./start_app.sh

# Install exactly what uv.lock records, dev tools included
uv sync

# Add or upgrade a package; commit pyproject.toml and uv.lock together
uv add <package>                    # --dev for a test or formatting tool
uv lock --upgrade-package <package>
```

The dev tools (pytest, pytest-mock, Black) are pinned exactly in
`pyproject.toml`, so CI and every local `.venv` run the same versions; new
ones arrive through Dependabot's grouped PR.

## Project Structure

```text
├── app.py              # Flask routes and API endpoints
├── gmail_manager.py    # Core Gmail API operations, caching, retries
├── gmail_auth.py       # OAuth 2.0 authentication flow
├── token_store.py      # Token persistence: local file (dev) or GCS (Cloud Run)
├── Dockerfile          # Cloud Run container (gunicorn), installs uv.lock
├── pyproject.toml      # Dependencies, for uv
├── uv.lock             # Every package pinned with its hash
├── scripts/            # deploy.sh (re-runnable Cloud Run setup),
│                       # required-apis.txt, login-alert.json
├── deploy.env.example  # Settings template for scripts/deploy.sh
├── .gcloudignore       # What a source deploy uploads
├── config.py           # Environment-based configuration
├── exceptions.py       # Custom exception hierarchy
├── logger.py           # Logging module
├── templates/          # Jinja2 templates
├── static/
│   ├── css/style.css           # All styling
│   └── js/         # message-management.js, message-frame.js,
│                   # message-status.js
├── tests/              # pytest suite (Gmail API faked at HTTP boundary)
│   ├── fake_gcloud/    # strict fake gcloud for the deploy.sh tests
│   └── js/             # vitest suite (jsdom)
├── CHANGELOG.md        # Release history — the past
└── docs/
    ├── ARCHITECTURE.md      # System design + diagram — the present
    ├── ROADMAP.md           # Pointer index of open work — the future
    ├── KNOWN_ISSUES.md      # KI-nn entries, most severe first
    ├── ENHANCEMENTS.md      # ENH-nn entries, highest priority first
    ├── OPEN_QUESTIONS.md    # UNK-nn entries, decisions first
    ├── PHASE_RECORD.md      # The phase in flight, if any
    ├── GMAIL_SETUP.md       # Google Cloud project, OAuth client, labels
    ├── MOCKUPS.md           # Screen-by-screen UI reference
    └── architecture.*       # Diagram source, render, generator
```

## Key Files

| File | Purpose |
| ------ | --------- |
| `app.py` | All HTTP routes, API endpoints, OAuth routes, error handling |
| `gmail_manager.py` | Gmail API wrapper: fetching, parsing, labels, caching |
| `gmail_auth.py` | Web-based OAuth flow with dynamic redirect URIs, credential storage, token refresh |
| `config.py` | Loads and validates environment variables |
| `scripts/deploy.sh` | Builds or redeploys the Cloud Run service; reads `deploy.env` as data |
| `message-management.js` | Selection mode, bulk ops, sorting, UI interactions |
| `message-status.js` | Message page: read/Read-Later state, the two toggles, auto-mark-as-read |

## Environment Variables

Create `.env` from `.env.example`:

```dotenv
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

`PORT` (default 5000) may be set locally when port 5000 is taken; Cloud Run sets it on its own.

Deployment-only variables (set on Cloud Run, not in local `.env`): `HOST`, `APP_BASE_URL` (drives the OAuth redirect URI), `SECURE_COOKIES`, `ALLOWED_USER_EMAIL` (enables the auth gate; required when any of `TOKEN_GCS_BUCKET`, an `https` `APP_BASE_URL`, `SECURE_COOKIES`, a non-loopback `HOST` or Cloud Run's `K_SERVICE` is set; there is no opt-out), `CREDENTIALS_FILE` (Secret Manager mount path; unset, the app uses the single `client_secret_*.json` in the working folder), `TOKEN_GCS_BUCKET` (switches token storage from local file to GCS).

## Code Patterns

### API Response Format

All API endpoints return:

```json
{"success": true, "data": {...}}
{"success": false, "error": "message"}
```

### Security

- **CSRF Protection**: Flask-WTF with session-based tokens (no expiration)
- **Email body isolation**: the sanitized body renders inside a sandboxed
  `srcdoc` iframe (`templates/message.html`), not inline in the app's document.
  Scope isolation therefore comes from the browser's document boundary, not
  from parsing CSS — an email's selectors physically cannot match app chrome.
  Because of that, `<style>` blocks and inline `style=` declarations pass
  through **unfiltered** for newsletter fidelity
  (`_PassthroughCSSSanitizer`). `<script>` is still stripped before bleach, and
  bleach still applies the tag/attribute allowlist behind the sandbox.
  - **The sandbox invariant**: `allow-same-origin allow-popups
    allow-popups-to-escape-sandbox`, and **never `allow-scripts`**.
    `allow-same-origin` is required, not incidental — `message-frame.js` reads
    `contentDocument` to size the frame, so removing it silently breaks
    auto-height.
  - **Links** are rewritten by `_LinkTargetFilter` to `target="_blank"
    rel="noopener noreferrer"`, overwriting whatever the email asked for. An
    escaped-sandbox tab would otherwise keep a `window.opener` handle on a
    frame that is same-origin with the app — enough to navigate the app's own
    tab to a phishing page. Fragment-only and href-less anchors are left alone,
    so a newsletter's table of contents still scrolls.
  - **`img src`** must be an absolute `http(s)` URL (`_img_attribute_allowed`),
    which drops relative and protocol-relative URLs. Do **not** add `data` to
    bleach's `protocols`: it would also permit `<a href="data:text/html,…">`,
    which an escaped-sandbox tab would execute.
  - **The bleach `Cleaner` is built per call.** It owns a stateful html5lib
    parser and is not thread-safe; sharing one across gunicorn's threads
    corrupts the parse and can hand one message's body to another request.
    Construction costs ~0.1 ms against a path that already waited on the Gmail
    API. `test_sanitize_html_is_thread_safe` guards this.
- **HTML Escaping**: `escapeHtml()` function in JavaScript for user content
- **Auth gate** (deployed only): with `ALLOWED_USER_EMAIL` set, a `before_request` hook requires a session authenticated as that account on every route except `/authorize`, `/oauth2callback`, `/logout`, and static files; the OAuth callback verifies which account was authorized *before* saving the token, validates OAuth `state` against the session (login-CSRF), and rotates the session on login. The gate fails closed: `Config` refuses to start when the app looks internet-facing without `ALLOWED_USER_EMAIL`, and the Dockerfile sets `HOST=0.0.0.0` so every container run counts. `Config` also refuses `FLASK_DEBUG` on a non-loopback `HOST`, since the debugger runs arbitrary Python
- **Session lifecycle**: cookies are HttpOnly + SameSite=Lax (+ Secure when deployed) with a 7-day `PERMANENT_SESSION_LIFETIME` that each request renews, so it limits inactivity and not age (KI-40); on successful sign-in `session.clear()` rotates the session (drops any pre-login/attacker-seeded keys → fresh signed cookie, defeats fixation); `POST /logout` clears the session in that browser only
- **Login-notification log**: successful sign-in emits a structured `login-event` line (authenticated_user, ip via ProxyFix'd `remote_addr`, user_agent) — a Cloud Monitoring log-based alert matches the `login-event` marker and emails the owner, at most once every five minutes
- **Response headers**: `add_header` sets CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy` on every response. CSP `script-src` uses a per-request nonce (`csp_nonce()` on `flask.g`, exposed to templates via context processor; no `'unsafe-inline'` for scripts), so only our own nonced inline `<script>` blocks run — no page uses inline `on*=` handlers. `style-src` keeps `'unsafe-inline'` because sanitized email bodies carry inline styles.
- **Error messages**: `@api_handler` / `@page_handler` log internal exception detail and show the client a message from a fixed set. `describe_gmail_failure()` in `app.py` picks it: rate limit (429), Gmail not responding (5xx), Gmail unreachable (network), or Gmail refused the request with its HTTP status. Anything else gets a generic message. Gmail's own error text is never shown
- **Thread-safe Gmail transport**: every `HttpRequest` gets a fresh `AuthorizedHttp` via `requestBuilder` (httplib2 is not thread-safe under gunicorn threads); token refreshes are lock-serialized and written back to the token store via `_wrap_credentials_refresh`

### Decorators Used

- `@app.route()` - Flask routing
- `@api_handler` - Standardized API error handling and Gmail initialization (JSON routes)
- `@page_handler` - Gmail init + error handling for HTML page routes (redirects to `/authorize` when auth is needed, error page from `describe_gmail_failure()` otherwise)
- `@retry_with_backoff()` - Exponential backoff for transient failures (5xx, 429, network errors, and the 403 Gmail returns when a per-user quota runs out; `is_transient_http_error()` decides)

### Caching

Multi-level TTL-based caching via `CacheStore` class in `gmail_manager.py`:

- `_message_cache` - Full message details
- `_summary_cache` - Message summaries (metadata only, no body)
- `_label_details_cache` - Label counts (messagesTotal, messagesUnread)

`_labels_cache` and `_label_map_cache` hold the label list itself. They have no
TTL and nothing clears them, so a label created or renamed in Gmail stays
invisible until the process restarts — see
[docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md#ki-08).

Cache invalidation: Call `_invalidate_caches(message_id, clear_label_counts=True)` after any email modification. Single-message operations handle this via the `_modify_message()` wrapper; bulk operations (`bulk_modify()`, `bulk_delete_messages()`) invalidate per-message caches and clear label counts **once** after the whole operation.

When a single-message write *fails*, `_modify_message()` always invalidates
that message's entries — the write may have landed before the error, so the
cached copy is untrustworthy. Whether it also clears the **shared** label
counts depends on the status: `DEFINITIVE_REJECTION_STATUSES`
(400, 401, 403, 404) means Gmail changed nothing, so the counts stay and an
outage does not amplify refetches across every label. Anything else — 5xx,
429, a 408 timeout, a dropped connection — may have been applied, so the
counts go too. The set is a whitelist on purpose: an unfamiliar 4xx costs one
refetch instead of serving a stale count.

### Gmail API Batching

Multi-item reads go through the Gmail batch HTTP endpoint instead of one request per item:

- `_execute_batch(keyed_requests)` executes up to `BATCH_CHUNK_SIZE` (10 — Gmail runs batch items concurrently and caps per-user concurrency) requests per HTTP round-trip, returning per-item `(response, exception)` pairs; a failed item never fails the batch. `_batched_fetch()` re-batches per-item transient failures (the same rule) with backoff before degrading.
- `get_message_summaries()` and `_get_label_details_many()` batch their cache misses this way.
- Bulk label changes use the native `users().messages().batchModify()` API (single call, up to 1000 ids). Bulk trash sends individual `trash()` calls through the batch endpoint (Gmail has no bulk trash; `batchDelete` is permanent deletion and must never be used).

Automatic cleanup: `CacheStore` removes expired entries every 10 set operations.

### Error Handling

Custom exceptions in `exceptions.py` map to HTTP status codes:

- `ValidationError` → 400
- `AuthenticationError` → 401
- `NotFoundError` → 404 — raised when a label name cannot be resolved
- `GmailAPIError` → 502, or 429 for a rate limit — `api_handler` translates a
  `googleapiclient` `HttpError` or a network error escaping the manager into
  this, with the message and status `describe_gmail_failure()` picks. Gmail's
  own error text is logged, never returned.

**Single-message writes and the reads behind the message page raise; they do
not report failure in a return value.** That covers `_modify_message()` and
its five callers, `get_label_messages()`, `_get_message_labels()`,
`get_message_status()` and `get_message_details()`: failures propagate so
`@retry_with_backoff` retries transient ones and the route reports persistent
ones.

Two families deliberately still degrade rather than raise, because one bad
item must not fail a whole page. Bulk operations report per-message outcomes
in a dict, and the batched reads (`_batched_fetch()`,
`_get_label_details_many()`, `get_label_counts()`) omit or placeholder the
items they could not fetch.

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

- The OAuth client file (**client_secret_*.json**, Google's download name) and
  **token.json** are git-ignored and user-specific
- Email HTML is sanitized with bleach to prevent XSS
- Labels use `/` delimiter for hierarchy (e.g., `Parent/Child/Grandchild`)
- The app uses `gmail.modify` OAuth scope (read + modify, no permanent delete)
- Delete operations move to Trash (recoverable), not permanent deletion

## Testing

Python tests live in `tests/` and run with pytest; client-side JS tests live
in `tests/js/` and run with vitest:

```bash
pytest                  # Python (Flask routes, GmailManager, sanitizer)
npm test                # JavaScript (vitest + jsdom); npm install first
```

- Development follows strict TDD: write a failing test before any production code change.
- The Gmail API is faked at the HTTP boundary (`HttpMockSequence` + static discovery in `tests/conftest.py`), so tests exercise the real client-library code paths with no network access.
- Flask route tests inject `FakeGmailManager` (see `tests/conftest.py`); CSRF is disabled in test config.
- **JS tests** (`tests/js/`, `vitest.config.js`): `message-management.js` is a classic IIFE script (no ES exports), so tests load it via `readFileSync` + `new Function` into a jsdom DOM and drive the public `initializeMessageManagement()` API. `node_modules` is gitignored (no trailing slash, so the pattern also matches a symlink); `package.json` pins vitest + jsdom.
- Dev dependencies: `uv sync` (Python); `npm install` (JS).

Manual browser verification at <http://127.0.0.1:5000> remains the end-to-end check before each phase is committed.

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
3. For single-message modifications, use `_modify_message()` wrapper which handles cache invalidation automatically and lets failures propagate; for bulk modifications use `bulk_modify()` (batchModify) or `bulk_delete_messages()` (trash via batch endpoint)
4. Do not add a `try/except` that returns an empty or falsy value on error. That is the root cause behind KI-01, KI-02 and KI-04: it hides the failure from `@retry_with_backoff` so nothing is retried, and hands the caller an answer indistinguishable from a real one
5. For read-only operations, cache results using the appropriate `CacheStore`

### Modifying email counts display

- Counts come from `_get_label_details_many()` in `gmail_manager.py` (batched, cached)
- Hierarchy view renders counts in `templates/hierarchy.html`

## Repository Conventions

- **Default branch**: `main`, protected, with the rules enforced on admins
  too. Every change lands by pull request, and `main` requires linear history
  and resolved conversations but no approving review. Linear history rejects
  merge commits even though the repo setting allows them, so a PR lands by
  squash. A merge also needs the `python`, `js` and
  `container` jobs of `.github/workflows/ci.yml` to pass. GitHub then tags the squash commit
  `v<version>` (`.github/workflows/tag-release.yml`). GitHub deletes the remote branch on merge; delete
  the local one yourself.
- **Deploy is the last release step.** After the tag and branch cleanup,
  re-run `scripts/deploy.sh` from a clean `main` — see
  [Redeploy](README.md#redeploy).
  Then load the site and read the footer: it must show the version just
  tagged. Until that deploy runs, the release exists in git alone and the
  running app is the previous version.
- **Version**: `config.py` holds `__version__`, exposed to templates as
  `app_version` and rendered in the footer of every page. Cutting a
  `CHANGELOG.md` release means bumping it in the same commit —
  `tests/test_version.py` compares the two and fails on drift.
- **Docs by tense**: `CHANGELOG.md` is the past, `README.md` /
  `docs/ARCHITECTURE.md` / this file are the present, and
  `docs/ROADMAP.md` with `KNOWN_ISSUES.md`, `ENHANCEMENTS.md` and
  `OPEN_QUESTIONS.md` are the future. A fact lives in exactly one of them.
- **Root holds** `README.md`, `AGENTS.md`, `CHANGELOG.md`, `LICENSE`. Every
  other doc lives in `docs/`, named in `ALL_CAPS.md`.
- **This is a public repository.** Documentation describes a standard Python
  setup that anyone can follow. Machine-specific conventions — where a
  contributor keeps their virtualenv, how their editor is configured — belong
  in their own global config, never in these files.
- **Security items are rated at least High.** Anything touching the sanitizer,
  the OAuth flow, the session or auth gate, the token store, or information
  disclosure gets `High` in `docs/KNOWN_ISSUES.md` or `docs/ENHANCEMENTS.md`,
  whatever its blast radius looks like in isolation. `docs/OPEN_QUESTIONS.md`
  has no severity axis, so a security question is marked `**Security**` on its
  `Kind` line and sorts ahead of the others. Rate by this floor when filing,
  not afterwards.

## External Constraints

- **Only the account that created the Google Cloud project can sign in.**
  The project uses Google Auth Platform Personal mode, which allows no other
  account, and an existing project cannot be converted to it. Moving the app
  to another account means a new project.
- **The Google account must stay out of the Advanced Protection Program.**
  APP blocks unverified third-party apps from Gmail data. Google does not say
  whether a Personal-mode app is exempt, so treat it as blocked. Toggling APP
  around a refresh does not work: enrolment blocks access immediately. Manual
  hardening steps are in [docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md).

## Decisions Taken and Not Taken

Ideas considered and set aside. Recorded so they are not re-litigated. None of
these is planned work; open work lives in [docs/ROADMAP.md](docs/ROADMAP.md).

### A FastAPI port — deferred (2026-07-07)

Was going to be part of "Phase 3", with a Firestore sync worker, to make
browsing instant. Batching and pagination already made the app fast enough
for daily use. The sync worker came back on 2026-12-07 with a new driver,
search, and is now part of [ENH-12](docs/ENHANCEMENTS.md#enh-12).

The FastAPI port does not stand on its own. Async I/O helps little
because gunicorn threads already handle the concurrency and the Gmail client
is synchronous, so an async port would wrap blocking calls in threadpools
anyway. Pydantic validation is nicer than the hand-rolled validators, but they
work. Dependency injection replacing module globals is a real but cosmetic
gain. Auto-generated `/docs` is worth nothing with no external API consumers.
Against that sits a full rewrite of every route, the auth gate, CSRF, sessions
and Jinja rendering — real regression risk in tested, working code.

Reconsider only if the routes get rewritten anyway or the app's own web layer
grows a real API surface. ENH-12's MCP endpoint is planned as a separate
service, so it does not call for the port.

### Gmail push notifications — not applicable

Gmail `watch` + Pub/Sub would cut the staleness of out-of-band changes from
minutes to seconds, but only if a sync worker exists. With direct API reads
there is nothing to push to. ENH-12 would build one; weigh push against
polling when choosing its trigger.

### Offline reading via a service worker — rejected

iOS has no background sync and evicts storage from web apps, so the offline
cache would be empty exactly when it is needed. Revisit only if reading
offline becomes a real need on a platform that supports it.

### Identity-Aware Proxy in front of Cloud Run — not taken

IAP would stop unauthenticated traffic before it reaches the app. The
app-level auth gate, the login alert and "Sign Out All Devices" already
restrict access to the owner, and the direct Cloud Run integration may still
need an external HTTPS load balancer at roughly $18/month. The defense in
depth does not pay for that.

### Login-audit view and per-device revocation — not taken

The global tripwire and kill-switch are done: every sign-in emits a
`login-event` line that triggers an email alert, and "Sign Out All Devices"
bumps a persisted session epoch that invalidates every session. What is left
is finer-grained — an in-app recent-sign-ins view, and revoking one device
rather than all. Per-device revocation needs a server-side session store,
because stateless signed-cookie sessions cannot be revoked individually. Low
value for one user.

### Sanitizing `<style>` blocks with a tinycss2 stylesheet sanitizer — rejected

bleach does not sanitize the contents of a `<style>` element: allowing the tag
passes raw CSS through, and `position:fixed`, `@import url(...)` and
`expression(...)` all survive. Recovering class-based newsletter layout that
way would need a hand-rolled tinycss2 sanitizer — parse the rules, filter
declarations against bleach's property allowlist, recurse into `@media`, drop
`@import`, `@font-face` and `url(...)`.

The decisive objection is not the declarations, it is the **selectors**. A
`<style>` block is a full stylesheet, so with the body rendered inline in the
app's own document an email's selectors reach outside the body and restyle app
chrome. Declaration filtering alone does not stop that; it also needs selector
scoping, which is security-critical hand-written CSS parsing where every bug is
a scope escape. The sandboxed iframe moves that guarantee onto the browser's
document boundary, where it is free and unbreakable, which is why the whole
tinycss2 workstream was dropped. See [CHANGELOG.md](CHANGELOG.md) for the
release that carries it.

### Two `<style>` sanitizer implementations that were tried and are unsafe

Recorded because both look reasonable and neither must be retried.

1. **Regex-stash the `<style>` span before bleach and reinsert it raw.** A
   regex, not a parser, then defines the `<style>` boundary, and the reinserted
   span bypasses bleach's tag and attribute stripping entirely.
2. **Run `html.unescape()` over bleach's output.** This is a live sanitizer
   bypass. bleach does not re-escape entities that were already in the source,
   so an email containing
   `<style>&lt;/style&gt;&lt;img src=x onerror=…&gt;</style>` has them decoded
   into real markup — an `<img>`, `<form>` or `<meta http-equiv=refresh>` that
   is not in `ALLOWED_TAGS`. It also corrupts valid CSS, turning an escaped
   quote inside a `content:` declaration into a string-terminating one.

The form that works sets `serializer.escape_rcdata = False`, which emits
rawtext verbatim while still escaping ordinary text nodes. It is boundary-safe
by construction: html5lib ends a rawtext element at the first literal
`</style>`, so the text can never contain one and verbatim emission cannot
break out.

### `<base href>` to stop email URLs reaching the app — rejected

Pointing the iframe's base at a dead host looked like a cheap way to stop
relative URLs in email resolving against the app. It fails three ways: the
app's CSP sets `base-uri 'self'`, which a `srcdoc` document inherits, so the
browser rejects the href outright; it would break in-email fragment links and
`url(#id)` references; and it does nothing about absolute URLs naming the app's
own origin. The `img src` predicate in `sanitize_html` handles the relative
case instead, and the rest remains open as KI-06.

### Passing email CSS through unparsed — accepted risk

In a script-less sandbox this is a deliberate trade, not an oversight.
`url()` in CSS can fetch a remote image, which is a tracking channel — but a
parallel one to `<img>`, which the app already permits and which is tracked
separately as ENH-04. CSS-selector exfiltration is inert here, because the
iframe document contains only the attacker's own email: there is no session
token, CSRF token or app state rendered inside it to steal. Overlay and
clickjacking attempts are confined to the frame's own rectangle, and
pathological CSS costs one tab in a single-user app.

### Rewriting history before the repository goes public — not taken (2026-12-06)

History holds the owner's Gmail address as commit author, the live custom
domain, a second subdomain, a retired Tailscale address and the old GCP
project ID. None is a secret: a scan of every commit found no token, key or
credential. Removing them would mean `git filter-repo` and a new repository,
because GitHub keeps each pull request's head ref and only GitHub Support can
purge it. That cost buys nothing. The owner is fine with the address being
public, a domain with a trusted TLS certificate is already listed in public
certificate-transparency logs, the Tailscale address is retired, and a deleted
project ID is never reused. The auth gate, which fails closed since 1.2.1, is
what protects the deployment, not the obscurity of its domain. The current
files were cleaned of the domain and the Tailscale address instead.
