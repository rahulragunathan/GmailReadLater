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
- [ ] **Phase 2 — Cloud Run deployment**: Dockerfile + gunicorn, dynamic
  host/port, `APP_BASE_URL`-based OAuth redirect, token storage in GCS,
  `credentials.json` via Secret Manager, app-level auth gate restricted to
  the owner's Google account, PWA/Add-to-Home-Screen polish.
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
- **Per-item retry inside batch responses**: `_execute_batch` retries the
  whole batch on transport-level 429/5xx, but an individual failed item
  within an otherwise-successful batch is not retried (it degrades to a
  placeholder/zero-count). Could collect retryable per-item failures and
  re-batch them once.
- **Offline reading via service worker**: deliberately rejected for now
  (iOS has no background sync and evicts storage); revisit only if
  reading on a plane becomes a real need.
- **Thread-safe HTTP transport (required for Phase 2)**: all requests share
  one `httplib2.Http` inside the service object, and httplib2 is not
  thread-safe. `CacheStore` is now lock-guarded, but concurrent requests
  (Flask `threaded=True` today, gunicorn `--threads` on Cloud Run) can
  interleave on the shared socket and produce transport errors. Fix in
  Phase 2 with the google-api-python-client `requestBuilder` recipe (fresh
  `AuthorizedHttp` per request).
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
- **Transient "(Error loading message)" placeholder cards** (observed
  2026-07-05: 67 placeholders from "Unknown" in Read Later, gone after a
  later reload). Mechanism: some/all items in a summary batch failed —
  most likely per-item 429s from bursty 40-wide batches — and failures
  degrade to placeholders which are deliberately not cached, so the next
  load refetches successfully. The fix is the "per-item retry inside batch
  responses" enhancement above (retry retryable per-item failures with
  backoff before falling back to a placeholder). App logs record the
  underlying error per item ("Batch item <id> failed: ...") — check
  `logs/` next time it happens to confirm 429 vs something else.
