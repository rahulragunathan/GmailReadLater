# Roadmap

Planned phases, potential enhancements, and known issues. Items graduate
from here into a phase branch when work starts; anything discovered
mid-phase that we choose not to fix immediately lands here instead of
getting lost.

## Planned Phases

- [x] **Phase 1 — Performance**: batch Gmail API calls (summaries, label
  counts), single-call bulk operations via `batchModify`, trash via the
  batch endpoint, threaded dev server, DOM updates instead of full-page
  reload after bulk actions.
- [x] **Interim — browsing fixes** (2026-07-05): hierarchy views render the
  first `MESSAGES_PER_PAGE` (default 100) messages and lazy-load the rest
  on scroll via `/api/hierarchy/<label>/messages`; sender grouping and the
  sender filter key on the display name only, so one sender using several
  addresses forms a single group.
- [x] **Phase 2 — Cloud Run deployment** (2026-07-07): Dockerfile +
  gunicorn, `APP_BASE_URL`-based OAuth redirect, token storage in GCS,
  `credentials.json` via Secret Manager, app-level auth gate (session +
  callback account verification), thread-safe per-request Gmail transport,
  maskable PWA icons. Deployed and verified from phone + desktop; see
  docs/cloud-run-deployment.md.
- **Next up — Security & hardening** (active priority): see the
  dedicated section below.
- **Deferred / revisit only if needed — Firestore sync + FastAPI port**
  (was "Phase 3"): a Firestore-backed metadata store with an incremental
  sync worker (Gmail `history.list` + Cloud Scheduler), sanitized bodies
  prefetched into Firestore, write-through on mutations, and a FastAPI
  port of the web layer. **Rationale for deferring:** the sole driver was
  making browsing instant, and Phase 1's batching + pagination already
  made the app fast enough for daily use. This is now a want-not-need —
  revisit only if browsing still feels slow in practice, or if
  near-real-time sync of changes made outside the app (e.g. in the Gmail
  mobile app) becomes a real need. The FastAPI port has no independent
  justification for a single-user app (see the FastAPI note at the bottom).

## Enhancements (not yet scheduled)

- **IAP hardening on Cloud Run**: put Google Identity-Aware Proxy directly
  in front of the Cloud Run service (`--iap`) so unauthenticated traffic
  never reaches the app. Verify the Cloud Run IAP integration is GA at
  deploy time; free and compatible with scale-to-zero.
- **Gmail push notifications**: replace Cloud Scheduler polling with Gmail
  `watch` + Pub/Sub push once Phase 3 lands, reducing out-of-band change
  staleness from ~10 minutes to seconds.
- **Inline CSS sanitization** *(bundled into the message-rendering bugfix
  branch alongside `get_message_details` retry / Back-nav, see Known
  Issues)*: bleach warns (`NoCssSanitizerWarning`) that the `style`
  attribute is allowed without a `css_sanitizer`, so inline style values are
  currently dropped during sanitization. Add `bleach[css]` (tinycss2-backed
  `CSSSanitizer`) to preserve safe inline styles in rendered newsletters
  (also silences the per-render warning).
- **JavaScript test harness**: message-management.js has no automated
  tests; both regressions found in browser testing so far (missing
  navigation-context save on card click, infinite-scroll initializer never
  wired into initialize()) were JS wiring bugs invisible to the Python
  suite. A minimal jsdom/vitest setup exercising initialize() against
  fixture HTML would catch this class. Alternatively arrives for free if
  Phase 3 slims the JS.
- **Offline reading via service worker**: deliberately rejected for now
  (iOS has no background sync and evicts storage); revisit only if
  reading on a plane becomes a real need.
- **Skip re-consent on repeat sign-ins**: the OAuth flow forces
  `prompt=consent` on every login to guarantee a refresh token; on the
  deployed app each new device/browser sign-in therefore shows the consent
  + unverified-app screens. Could request consent only when no refresh
  token exists server-side.
- **Artifact Registry cleanup**: repeated `gcloud run deploy --source .`
  accumulates container images (cents/month at worst). Periodically delete
  old images, or add a cleanup policy on the auto-created repo.
- **Per-item fallback for bulk label changes**: `batchModify` is
  all-or-nothing client-side — one invalid ID (e.g. a message deleted from
  another device since the page loaded) fails the whole selection. Could
  retry failed batchModify calls per-message (or via the batch endpoint)
  so one stale ID doesn't block the other 49.
- **Custom domain (e.g. `readlater.rahulragunathan.com`)**: map a subdomain
  of the user's existing domain (apex `rahulragunathan.com` is on GitHub
  Pages; a subdomain is independent — just a DNS record for `readlater`, no
  conflict) to the Cloud Run service, for a memorable URL instead of the
  `*.run.app` hash. Two mechanisms: (a) Cloud Run **direct domain mapping**
  (`gcloud run domain-mappings create`) — simplest, free, auto-managed TLS,
  but still Preview / regional / not production-recommended; (b) a **global
  external Application Load Balancer** in front of Cloud Run — production
  path, own TLS/CDN/Armor, but more setup and ~$18/mo for the forwarding
  rule. For a single-user app the direct mapping is likely fine. **App
  changes required either way**: set `APP_BASE_URL` to the new https URL and
  register `https://readlater.rahulragunathan.com/oauth2callback` in the
  OAuth client, then redeploy (session/OAuth are host-specific, so the
  redirect URI must match the domain used). Nice-to-have, not a need.
- **Login/session audit + revocation** (sensitivity: Gmail access): today
  there is **no per-session/per-device list** — the app uses stateless
  Flask signed-cookie sessions (nothing tracked server-side) and a single
  OAuth token used only by the Cloud Run service, so all Gmail access
  originates from there, not per device. *What's checkable now:* Cloud Run
  request logs (`gcloud run services logs read gmail-read-later --region
  us-central1`) show source IPs/timestamps of everyone hitting the app;
  Gmail's "Last account activity" (web UI → Details, bottom) lists
  "Authorized application" access; the Google Account connections page
  confirms/revokes the grant. To force-log-out **all** devices today: add a
  new version to the `gmail-flask-secret` secret and redeploy (rotates the
  cookie-signing key, invalidating every session). *What to build:* (1) a
  login audit log — record each successful `/oauth2callback` (timestamp,
  IP, user-agent) and surface a "recent sign-ins" view in the app; (2)
  selective session revocation ("sign out my other devices"), which needs a
  server-side session store or a session-epoch checked by the gate, since
  stateless cookies can't be individually revoked. Current `/logout` only
  clears the calling browser's cookie.
- **Login-notification email (decided: Option A)** — *app-side DONE
  (`feature/csp-nonces-login-audit`), ops step remaining*: email the owner on
  every *login* (the `/oauth2callback` success — NOT on app opens, which reuse
  the session and never hit OAuth). Chosen approach keeps the app
  **send-free**: the app now writes the structured `login-event` log line
  (authenticated_user, IP via `X-Forwarded-For`/ProxyFix, user_agent) ✅; the
  **remaining step** is a **Cloud Monitoring log-based alert** — create a
  log-based metric matching `login-event` (or an alert policy with a log
  query) and wire an email notification channel — so the tripwire lives
  outside the app and can't be suppressed by a compromised session, and no
  `messages.send` code path is added. Expected cadence: ~once per device per
  7 days (session lifetime) plus new devices / post-logout, so genuinely
  low-noise. (Rejected Option B — app sends the email itself via
  `gmail.modify`'s send capability — because it would add a send code path,
  enlarging the app's blast radius if breached.)

## Security & hardening — DONE (2026-07-07, `feature/security-hardening`)

The Phase 2 review's high-value auth findings were fixed in-phase (login-CSRF
state check, per-state OAuth flows, typed callback error codes, service
rebuild on re-auth, case-insensitive owner match, transport timeout,
debug-secret interlock, non-root container). A second audit confirmed those
hold, and this follow-up branch cleared **every** remaining item — both the
higher-value and the lower/latent ones — for a clean baseline:

- [x] **Session lifecycle**: `POST /logout` clears the session;
  `PERMANENT_SESSION_LIFETIME` = 7 days with `session.permanent` set on
  login; the session is cleared on login so no pre-existing keys survive.
- [x] **`FLASK_SECRET_KEY` via Secret Manager**: runbook now creates a
  `gmail-flask-secret` secret and mounts it via `--set-secrets` (never on
  the command line or in the env-var listing). *Applies on next deploy.*
- [x] **Security response headers**: `add_header` sets CSP,
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and
  `Referrer-Policy` on every response.
- [x] **Generic error messages**: `@api_handler` and the new `@page_handler`
  log internal detail and return generic messages.
- [x] **Credentials refresh under threads**: `_wrap_credentials_refresh`
  serializes refreshes with a lock and writes the (possibly rotated) token
  back to the store.
- [x] **`X-Forwarded-Host` trust dropped**: `ProxyFix` now takes only
  `x_for` + `x_proto`.
- [x] **`GcsTokenStore` fail-fast**: a missing/misnamed bucket raises a
  named error naming `TOKEN_GCS_BUCKET` instead of a late opaque `NotFound`.

Consolidation done on the same branch: `@page_handler` decorator (retires
four copies of the page-route try/except envelope) and a shared
`_load_message_page()` helper (hierarchy page + scroll fragment).

## Security & hardening — DONE (2026-07-08, `feature/csp-nonces-login-audit`)

Cleared the last two "remaining hardening ideas" plus the app-side of the
login-notification tripwire:

- [x] **CSP `script-src` nonces**: dropped `'unsafe-inline'` for scripts in
  favor of a per-request nonce (`csp_nonce()` memoized on `flask.g`, exposed
  to templates via the context processor and emitted in the CSP header). The
  three inline `<script>` blocks (base/index/hierarchy) carry the nonce; the
  five inline `on*=` handlers were moved off the markup — nav/back links use
  a delegated `data-loading` listener, the delete button an `addEventListener`
  keyed off the existing `MESSAGE_ID`. `style-src` keeps `'unsafe-inline'`
  (sanitized email bodies carry inline styles). Tests assert the nonce is
  present/per-request, matches the inline blocks, and that no page ships
  inline handlers.
- [x] **Session rotation on login**: documented and regression-guarded — the
  existing `session.clear()` on successful `/oauth2callback` drops every
  pre-login key and reissues a freshly-signed cookie, which is the practical
  equivalent of server-side session-id rotation for Flask's stateless
  cookie sessions (defeats fixation). Belt test asserts the cookie is
  reissued on login.
- [x] **Login-notification log line** (app-side of the tripwire below):
  successful sign-in emits a structured `login-event` line
  (authenticated_user, ip via ProxyFix'd `remote_addr`, user_agent). The
  Cloud Monitoring log-based alert that turns it into an email is the
  remaining **ops** step (see the enhancement item).

## Known Issues

- **`get_message_details` has no retry → a transient network blip renders a
  broken message page** (observed 2026-07-08, pre-existing; candidate
  `bugfix/message-detail-retry`). It's the only Gmail call not wrapped in
  `@retry_with_backoff`, so a one-off `messages.get(format=full)` failure
  (e.g. `SSLEOFError: UNEXPECTED_EOF_WHILE_READING`) is caught and returns
  `{}`; `view_message` then renders `message.html` with an empty `message`,
  so `MESSAGE_ID` is empty and the page fires `/api/message//status` and
  `/api/mark-read/` (404s). Confirmed transient: the id was valid
  (`/api/message/<id>/status` returned 200 on retry). Fix: (1) wrap the
  fetch in `@retry_with_backoff` like every other call; (2) when it still
  fails, render an error page instead of a silent empty shell. **Downstream
  symptom:** when a message page loads broken (empty `MESSAGE_ID`),
  `initializeNavigation()` can't match it in the saved `emailNavContext`, so
  it discards the context and the message's **Back link falls back to `/`
  (home) instead of the folder** — an intermittent "Back goes to homepage"
  that tracks the same transient failures. Fixing the retry/shell should
  clear it. **Also bundle into this bugfix:** make **Random-opened** emails
  return Back to the originating folder too — the Random path
  (`initializeRandomEmail`) currently navigates without calling
  `saveNavigationContext`, so Back falls to home; it should save the same
  context (visible ids + `listUrl` + label) before navigating, like the
  card/subject-link paths.
- **Relative image URLs in email bodies cause spurious `/message/<junk>`
  requests** (pre-existing, cosmetic log spam). A sanitized body with e.g.
  `<img src="spacer.gif">` resolves against the current page URL
  (`/message/<id>/`), so the browser fetches `/message/spacer.gif` → the
  message route → `get_message_details("spacer.gif")` → `HttpError 400
  Invalid id value`. Options: sanitize/strip relative `src`/`href`, or set a
  `<base>`/route guard. Low priority.
- **Google Advanced Protection Program is incompatible with this app**: APP
  on a consumer account blocks all unverified third-party OAuth apps from
  Gmail scopes, including our own OAuth client. This applies in every phase
  — hosting on Cloud Run doesn't change the OAuth client's unverified
  status. **Toggling APP on/off around token refreshes does not work**:
  enrolling revokes/blocks unverified-app access immediately, so the app is
  broken the entire time APP is on, not just when a token needs refreshing.
  The account must stay unenrolled.

  **Mitigation — stay unenrolled, harden the account manually** (gets most
  of APP's phishing protection without the app blocking):
  1. Register at least two hardware security keys and/or passkeys at
     https://myaccount.google.com/security (two, so losing one doesn't lock
     the account).
  2. Remove the weaker 2FA fallbacks so keys/passkeys are the only second
     factor: delete phone-number/SMS verification and authenticator-app
     codes from 2-Step Verification settings.
  3. Review account recovery options (recovery phone/email) — these are
     the residual attack surface APP would have tightened; keep them
     current and minimal.
  4. Periodically review https://myaccount.google.com/permissions and
     remove third-party access grants no longer used (APP would have done
     this filtering automatically).

  **OAuth token lifecycle** (why the app shouldn't need re-auth in normal
  use): access tokens last ~1 hour and are refreshed automatically via the
  stored refresh token. The refresh token itself does not expire on a
  schedule **provided the OAuth consent screen is set to "In production"**
  — if it's left in "Testing" status, refresh tokens expire every 7 days
  (forcing weekly re-login). Verify the publishing status in Google Cloud
  Console → APIs & Services → OAuth consent screen and publish to
  production (the app stays unverified; that's fine for personal use).
  Refresh tokens ARE revoked by: changing the account password (applies to
  Gmail scopes), 6+ months of no use, manual revocation, or APP
  enrollment. Regular use keeps the token exercised (the deferred sync
  worker would do so automatically, but isn't needed for this).

- Folder count badges on the hierarchy page are not updated in place after
  bulk operations (message cards are); counts refresh on next navigation
  because the label-details cache is invalidated.
- ~~Transient "(Error loading message)" placeholder cards~~ **FIXED**
  (`bugfix/batch-429-retry`, 2026-07-05). Root cause: Gmail executes a
  batch's requests concurrently and enforces a per-user concurrency cap
  (~10–15); 40-wide batches produced per-item `429 "Too many concurrent
  requests for user"` errors on large folders. Fix: `BATCH_CHUNK_SIZE`
  40 → 10, per-item 429/5xx failures re-batched with exponential backoff
  in `_batched_fetch`, and friendlier placeholder copy ("Message not
  loaded — refresh to try again") for the rare residual failure.

## Note: is the FastAPI port worth it?

Assessment (2026-07-07), recorded so we don't re-litigate from scratch.
The FastAPI port was only ever bundled into the deferred sync phase; on its
own merits, for a **single-user** app, the gains are modest:

- **Async I/O** — the headline FastAPI feature, but it helps little here.
  The app's concurrency is already handled by gunicorn threads, and the
  Gmail client library (`google-api-python-client`) is synchronous, so an
  async port would wrap blocking calls in threadpools anyway. No real
  throughput win at one user.
- **Pydantic request validation** — genuinely nicer than the hand-rolled
  `validate_message_ids` / `validate_label`, but those are ~15 lines total
  and already work.
- **Dependency injection** replacing module globals (`service`,
  `gmail_manager`, `authenticator`) — cleaner, and would retire the
  `_gmail_init_lock` dance. Real but cosmetic maintainability gain.
- **Auto `/docs`** — nice for a public API; this app has no external API
  consumers, so near-zero value.

Against that: a full rewrite of every route, the auth gate (Starlette
middleware), CSRF, sessions, and Jinja rendering — real regression risk in
code that now works and is test-covered. **Conclusion: not worth it as a
standalone effort.** Only reconsider if the sync worker gets built (then
the routes are being rewritten anyway) or if the app grows a real API
surface for other clients.
