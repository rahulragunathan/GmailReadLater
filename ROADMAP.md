# Roadmap

Planned work, potential enhancements, and known issues. Items graduate from
here into a branch when work starts; anything discovered mid-branch that we
choose not to fix immediately lands here instead of getting lost.

## Effort, cost & status at a glance

Quick index of everything still open — level of effort, whether it needs new
infrastructure/cost, and why it isn't being done now. Details are in the
sections below. **Nothing here is required**; the baseline app is complete and
deployed. The only items that touch cost are the two load-balancer-adjacent
ones (custom domain, IAP), and both have a $0 path.

| Item | LOE | New infra / cost | Status / why not now |
|---|---|---|---|
| **Custom domain** | Low | **Free** direct mapping (auto TLS); LB alternative ~$18/mo | **In progress** — awaiting Search Console TXT verification |
| **IAP hardening** | Med | Free path likely; may need an external HTTPS **load balancer (~$18/mo)** if the direct Cloud-Run-IAP integration isn't GA | Optional defense-in-depth — the app-level auth gate already restricts access to the owner |
| **Login/session audit + revocation** | Med–High | ~$0 (app code) | Optional — one OAuth token used only by Cloud Run; rotating the cookie secret already force-logs-out all devices |
| **Skip re-consent on repeat sign-ins** | Low–Med | None ($0) | Cosmetic UX — the consent screen on new devices is a minor annoyance, not a blocker |
| **Per-item fallback for bulk label changes** | Low–Med | None ($0) | Rare edge (a stale ID mid-session); current all-or-nothing is acceptable |
| **Sanitize `<style>` blocks** | Med | None ($0) | Fidelity nice-to-have; needs careful XSS testing before touching the sanitizer |
| **Relative image URLs → spurious `/message/<junk>`** | Low | None ($0) | Cosmetic log noise only |
| **Folder count badges not live-updated** | Low–Med | None ($0) | Minor — counts are correct on next navigation |
| **Artifact Registry cleanup** | Trivial | Saves ~cents/mo | Negligible cost; do opportunistically |
| **Gmail push notifications** | High | Pub/Sub (free tier) | Only relevant if the Firestore sync worker is built |
| **Offline reading (service worker)** | High | None | Rejected — iOS evicts storage / has no background sync |
| **Advanced Protection incompatibility** | N/A | $0 | External Google constraint — can't be coded away; mitigated by manual account hardening |
| **Firestore sync + FastAPI port** | **XL (weeks)** | Firestore + Scheduler + Pub/Sub — **~$0** on free tiers | **Deferred** — sole driver was browsing speed, which Phase 1 batching already solved; large rewrite risk for no felt benefit |

## Next up

- **Custom domain** `readlater.rahulragunathan.com` (ops, in progress): map the
  subdomain to the Cloud Run service for a memorable URL instead of the
  `*.run.app` hash. The apex `rahulragunathan.com` is unaffected — this is just
  a `readlater` DNS record (on Google Domains / Squarespace). Use Cloud Run
  **direct domain mapping** (`gcloud run domain-mappings create --service
  gmail-read-later --region us-central1 --domain readlater.rahulragunathan.com`),
  which is free with auto-managed TLS (a global external Application Load
  Balancer is the heavier ~$18/mo production alternative — overkill for one
  user). Prerequisite: verify domain ownership in Search Console (TXT record at
  the DNS provider) before the mapping can be created. **App change required:**
  set `APP_BASE_URL` to the new https URL and register
  `https://readlater.rahulragunathan.com/oauth2callback` in the OAuth client,
  then redeploy (session/OAuth are host-specific, so the redirect URI must
  match the domain used).

## Enhancements (not scheduled)

- **IAP hardening on Cloud Run**: put Google Identity-Aware Proxy directly in
  front of the service (`--iap`) so unauthenticated traffic never reaches the
  app. Verify the Cloud Run IAP integration is GA at deploy time; free and
  scale-to-zero compatible.
- **Login/session audit + revocation** (sensitivity: Gmail access): there is
  **no per-session/per-device list** today — the app uses stateless Flask
  signed-cookie sessions (nothing tracked server-side) and a single OAuth
  token used only by the Cloud Run service, so all Gmail access originates
  there, not per device. *Checkable now:* Cloud Run request logs
  (`gcloud run services logs read gmail-read-later --region us-central1`) show
  source IPs/timestamps; Gmail's "Last account activity" lists authorized-app
  access; the Google Account connections page confirms/revokes the grant. To
  force-log-out **all** devices: add a new version to the `gmail-flask-secret`
  secret and redeploy (rotates the cookie-signing key). *To build:* (1) a
  login-audit view surfacing the `login-event` lines the app now emits; (2)
  selective revocation ("sign out my other devices"), which needs a
  server-side session store or a session-epoch checked by the gate — stateless
  cookies can't be individually revoked; `/logout` only clears the calling
  browser.
- **Skip re-consent on repeat sign-ins**: the OAuth flow forces
  `prompt=consent` on every login to guarantee a refresh token, so each new
  device/browser sign-in shows the consent + unverified-app screens. Could
  request consent only when no refresh token exists server-side.
- **Per-item fallback for bulk label changes**: `batchModify` is
  all-or-nothing client-side — one invalid ID (e.g. a message deleted from
  another device since the page loaded) fails the whole selection. Could retry
  failed calls per-message so one stale ID doesn't block the other 49.
- **Gmail push notifications**: replace Cloud Scheduler polling with Gmail
  `watch` + Pub/Sub push *if* the Firestore sync worker is ever built,
  reducing out-of-band change staleness from ~10 minutes to seconds.
- **Sanitize `<style>` blocks instead of dropping them**: `sanitize_html`
  strips `<head><style>` blocks wholesale (XSS safety), so newsletters that
  center/lay-out via CSS classes lose it and can render left-aligned. Inline
  `style=` attributes are now preserved (see Completed); extending a CSS
  sanitizer to `<style>` block contents would recover class-based layout.
- **Offline reading via service worker**: deliberately rejected for now (iOS
  has no background sync and evicts storage); revisit only if reading on a
  plane becomes a real need.
- **Artifact Registry cleanup**: repeated `gcloud run deploy --source .`
  accumulates container images (cents/month at worst). Periodically delete old
  images, or add a cleanup policy on the auto-created repo.

## Known Issues

- **Relative image URLs in email bodies cause spurious `/message/<junk>`
  requests** (cosmetic log spam). A sanitized body with e.g.
  `<img src="spacer.gif">` resolves against the current page URL
  (`/message/<id>/`), so the browser fetches `/message/spacer.gif` → the
  message route → `get_message_details("spacer.gif")` → `HttpError 400 Invalid
  id value`. Options: strip/rewrite relative `src`/`href`, or add a route
  guard. Low priority.
- **Folder count badges aren't updated in place after bulk operations**
  (message cards are). Counts refresh on next navigation because the
  label-details cache is invalidated.
- **Google Advanced Protection Program (APP) is incompatible with this app**:
  APP on a consumer account blocks all unverified third-party OAuth apps from
  Gmail scopes, including our own OAuth client — in every phase; hosting on
  Cloud Run doesn't change the client's unverified status. Toggling APP on/off
  around token refreshes does **not** work: enrolling blocks unverified-app
  access immediately, so the app is broken the whole time APP is on. The
  account must stay unenrolled.

  **Mitigation — stay unenrolled, harden the account manually** (most of APP's
  phishing protection without the app blocking):
  1. Register ≥2 hardware security keys and/or passkeys at
     https://myaccount.google.com/security (two, so losing one doesn't lock
     the account).
  2. Remove weaker 2FA fallbacks (SMS, authenticator codes) so keys/passkeys
     are the only second factor.
  3. Keep account recovery options (recovery phone/email) current and minimal
     — the residual attack surface APP would have tightened.
  4. Periodically prune https://myaccount.google.com/permissions.

  **OAuth token lifecycle** (why re-auth shouldn't be needed in normal use):
  access tokens last ~1 hour and refresh automatically via the stored refresh
  token. The refresh token does not expire on a schedule **provided the OAuth
  consent screen is "In production"** — if left in "Testing", refresh tokens
  expire every 7 days (weekly re-login). Verify in Cloud Console → APIs &
  Services → OAuth consent screen and publish to production (the app stays
  unverified; fine for personal use). Refresh tokens ARE revoked by: changing
  the account password, 6+ months of no use, manual revocation, or APP
  enrollment.

## Deferred — Firestore sync + FastAPI port

Was "Phase 3": a Firestore-backed metadata store with an incremental sync
worker (Gmail `history.list` + Cloud Scheduler), sanitized bodies prefetched
into Firestore, write-through on mutations, and a FastAPI port of the web
layer. **Deferred** because the sole driver was making browsing instant, and
Phase 1's batching + pagination already made the app fast enough for daily
use. Revisit only if browsing feels slow in practice, or if near-real-time
sync of out-of-app changes (e.g. archiving in the Gmail mobile app) becomes a
real need.

**Is the FastAPI port worth it on its own?** (assessed 2026-07-07, recorded so
we don't re-litigate.) For a single-user app the gains are modest: async I/O
helps little (gunicorn threads already handle concurrency; the Gmail client is
synchronous, so an async port wraps blocking calls in threadpools anyway);
Pydantic validation is nicer than the ~15-line hand-rolled validators but they
work; dependency injection replacing module globals is a real-but-cosmetic
maintainability gain; auto `/docs` has near-zero value with no external API
consumers. Against that: a full rewrite of every route, the auth gate, CSRF,
sessions, and Jinja rendering — real regression risk in tested, working code.
**Not worth it standalone;** only reconsider if the sync worker gets built
(routes are rewritten anyway) or the app grows a real API surface.

## Completed

- [x] **Phase 1 — Performance** (2026-07): batched Gmail API calls (summaries,
  label counts), single-call bulk ops via `batchModify`, trash via the batch
  endpoint, threaded dev server, in-place DOM updates after bulk actions.
- [x] **Interim — browsing fixes** (2026-07-05): hierarchy views render the
  first `MESSAGES_PER_PAGE` (default 100) messages and lazy-load the rest on
  scroll; sender grouping/filter key on display name only, so one sender using
  several addresses forms one group. Also fixed transient "(Error loading
  message)" cards — `BATCH_CHUNK_SIZE` 40→10 with per-item 429/5xx re-batching
  (`bugfix/batch-429-retry`), since Gmail caps per-user batch concurrency.
- [x] **Phase 2 — Cloud Run deployment** (2026-07-07): Dockerfile + gunicorn,
  `APP_BASE_URL`-based OAuth redirect, token in GCS, `credentials.json` via
  Secret Manager, app-level auth gate (session + callback account
  verification), thread-safe per-request Gmail transport, maskable PWA icons.
  See docs/cloud-run-deployment.md.
- [x] **Security & hardening** (2026-07-07, `feature/security-hardening`):
  login-CSRF state check, per-state OAuth flows, typed callback errors,
  service rebuild on re-auth, case-insensitive owner match, session lifecycle
  (`/logout`, 7-day lifetime, clear-on-login), `FLASK_SECRET_KEY` via Secret
  Manager, security response headers, generic error messages
  (`@api_handler`/`@page_handler`), lock-serialized credential refresh with
  write-back, `X-Forwarded-Host` trust dropped, `GcsTokenStore` fail-fast.
- [x] **CSP nonces / session rotation / login-event log** (2026-07-08,
  merged): `script-src` dropped `'unsafe-inline'` for a per-request nonce
  (`csp_nonce()` on `flask.g`); inline `<script>` blocks carry it and the five
  inline `on*=` handlers moved to delegated/`addEventListener` wiring;
  `session.clear()` on login documented + guarded as fixation defense;
  structured `login-event` log line emitted on sign-in.
- [x] **Login-notification alert** (2026-07-11, ops): the tripwire on top of
  the `login-event` log line is live — a Cloud Monitoring **log-based alert
  policy** ("Gmail Read Later — Login Event", severity CRITICAL) matches
  `resource.type="cloud_run_revision"
  resource.labels.service_name="gmail-read-later" "login-event"` and emails the
  owner (email notification channel, one message per 5 min). Keeps the app
  send-free (the tripwire lives outside it, can't be suppressed by a
  compromised session, and adds no `messages.send` code path). Managed in the
  GCP console / via `gcloud beta monitoring policies`.
- [x] **Message-render robustness** (2026-07-11,
  `bugfix/message-render-robustness`): (1) removed the internal catch-all in
  `get_message_details` that swallowed transient errors before
  `@retry_with_backoff` could retry — transient `messages.get` failures now
  retry, and a persistent failure raises an error page instead of a broken
  empty shell; (2) **inline CSS sanitization** via `bleach[css]`
  (tinycss2-backed `CSSSanitizer`) — safe inline styles survive (dangerous
  ones dropped), silencing `NoCssSanitizerWarning`; (3) **Random-opened emails
  save nav context** so Back returns to the folder, and the message-page Back
  link initializes on `DOMContentLoaded` (no longer waits on the status API);
  (4) removed app-imposed table cell borders so newsletters render natively;
  (5) **JavaScript test harness** — vitest + jsdom (`npm test`), covering the
  Random nav-context save.
