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
- [ ] **Phase 3 — Server-side sync + FastAPI port**: Firestore-backed
  message metadata store, incremental sync worker (Gmail `history.list` +
  Cloud Scheduler), sanitized bodies stored/prefetched in Firestore,
  synchronous write-through for mutations, FastAPI port of the web layer
  (dependency injection, Pydantic validation).

## Enhancements (not yet scheduled)

- **IAP hardening on Cloud Run**: put Google Identity-Aware Proxy directly
  in front of the Cloud Run service (`--iap`) so unauthenticated traffic
  never reaches the app. Verify the Cloud Run IAP integration is GA at
  deploy time; free and compatible with scale-to-zero.
- **Gmail push notifications**: replace Cloud Scheduler polling with Gmail
  `watch` + Pub/Sub push once Phase 3 lands, reducing out-of-band change
  staleness from ~10 minutes to seconds.
- **Inline CSS sanitization**: bleach warns (`NoCssSanitizerWarning`) that
  the `style` attribute is allowed without a `css_sanitizer`, so inline
  style values are currently dropped during sanitization. Add
  `bleach[css]` (tinycss2-backed `CSSSanitizer`) to preserve safe inline
  styles in rendered newsletters.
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

### Deferred from the Phase 2 security review (2026-07-07)

The high-value auth findings were fixed in the phase (login-CSRF state
check, per-state OAuth flows, typed callback error codes, service rebuild
on re-auth, case-insensitive owner match, transport timeout, debug-secret
interlock, non-root container). These lower-severity items were logged:

- **Session lifecycle**: no logout route, no session expiry, and (since
  `WTF_CSRF_TIME_LIMIT=None`) the session signature never ages out. A
  leaked cookie grants mailbox-UI access until `FLASK_SECRET_KEY` is
  rotated. Add a `/logout` (clears session) and a `PERMANENT_SESSION_LIFETIME`;
  consider rotating the session id on login.
- **`FLASK_SECRET_KEY` via env var**: currently generated inline into
  `--set-env-vars`, so it lands in shell history and `gcloud run services
  describe`. Move it to Secret Manager and mount via `--set-secrets`.
- **Shared-credentials refresh under threads**: every per-request
  `AuthorizedHttp` shares one `Credentials`; `google_auth_httplib2` has no
  refresh lock, so concurrent 401-triggered refreshes can race, and a
  refresh from this path isn't written back to the token store (fine while
  Google doesn't rotate the refresh token; the GCS copy still has it).
  Consider a refresh lock + write-back, or `min-instances=1` to avoid cold
  refresh storms.
- **`X-Forwarded-Host` trust**: `ProxyFix(x_host=1)` trusts a header Cloud
  Run doesn't strip. Harmless while `APP_BASE_URL` is set (redirect URI
  ignores `request.host`), but a poisoned host could taint any future
  `url_for(_external=True)`. Drop `x_host` or pin the host.
- **`GcsTokenStore` missing-bucket clarity**: a typo'd `TOKEN_GCS_BUCKET`
  surfaces only as a late `save()` NotFound behind the generic error page;
  fail fast with a named error at startup.
- **Per-item fallback for bulk label changes**: `batchModify` is
  all-or-nothing client-side — one invalid ID (e.g. a message deleted from
  another device since the page loaded) fails the whole selection. Could
  retry failed batchModify calls per-message (or via the batch endpoint)
  so one stale ID doesn't block the other 49.

## Known Issues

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
  enrollment. Phase 3's scheduled sync will keep the token continuously
  exercised.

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
