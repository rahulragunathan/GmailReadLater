# Roadmap

Planned work, potential enhancements, and known issues. Items graduate from
here into a branch when work starts; anything discovered mid-branch that we
choose not to fix immediately lands here instead of getting lost.

## Effort, cost & status at a glance

Quick index of everything still open — level of effort, whether it needs new
infrastructure/cost, and why it isn't being done now. Details are in the
sections below. **Nothing here is required**; the baseline app is complete and
deployed, on a custom domain, with a login-alert tripwire. The only remaining
item that touches cost is IAP (which has a $0 path).

| Item | LOE | New infra / cost | Status / why not now |
|---|---|---|---|
| **Dependabot alerts (9, npm dev deps)** | Low | None ($0) | Open — all 9 sit in the `vitest` dev tree and none ship to production (`npm audit --omit=dev` reports 0). One `vitest` major bump clears them |
| **IAP hardening** | Med | Free path likely; may need an external HTTPS **load balancer (~$18/mo)** if the direct Cloud-Run-IAP integration isn't GA | Optional defense-in-depth — the app-level auth gate (and now epoch-based "sign out everywhere") already restrict access to the owner |
| **Login-audit view + per-device revocation** | Med–High | ~$0 (app code) | Optional — global "sign out everywhere" already shipped; a per-device *list* + selective revocation needs a server-side session store, low value for one user |
| **Sanitize `<style>` blocks** | Med–High | None ($0) | Deferred — bleach does **not** sanitize `<style>` element contents (verified), so this needs a hand-rolled tinycss2 stylesheet sanitizer + XSS review; re-expands the sanitizer's attack surface for a partial fidelity gain |
| **Gmail push notifications** | High | Pub/Sub (free tier) | Only relevant if the Firestore sync worker is built |
| **Offline reading (service worker)** | High | None | Rejected — iOS evicts storage / has no background sync |
| **Advanced Protection incompatibility** | N/A | $0 | External Google constraint — can't be coded away; mitigated by manual account hardening |
| **Firestore sync + FastAPI port** | **XL (weeks)** | Firestore + Scheduler + Pub/Sub — **~$0** on free tiers | **Deferred** — sole driver was browsing speed, which Phase 1 batching already solved; large rewrite risk for no felt benefit |

## Enhancements (not scheduled)

- **IAP hardening on Cloud Run**: put Google Identity-Aware Proxy directly in
  front of the service (`--iap`) so unauthenticated traffic never reaches the
  app. Verify the Cloud Run IAP integration is GA at deploy time; free and
  scale-to-zero compatible.
- **Login-audit view + per-device revocation** (sensitivity: Gmail access):
  the global tripwire + kill-switch are done — every sign-in emits a
  `login-event` line (→ email alert) and the **"Sign out everywhere"** button
  bumps a persisted session epoch that invalidates all sessions. What remains
  is finer-grained: (1) an in-app **recent-sign-ins view** surfacing the
  `login-event` data (would query Cloud Logging or a small event store); (2)
  **per-device** selective revocation ("sign out *this* device"), which needs a
  server-side per-session store — stateless signed-cookie sessions can't be
  individually revoked. Low value for a single user, hence unscheduled.
- **Gmail push notifications**: replace Cloud Scheduler polling with Gmail
  `watch` + Pub/Sub push *if* the Firestore sync worker is ever built,
  reducing out-of-band change staleness from ~10 minutes to seconds.
- **Sanitize `<style>` blocks instead of dropping them**: `sanitize_html`
  strips `<head><style>` blocks wholesale (XSS safety), so newsletters that
  center/lay-out via CSS classes lose it and can render left-aligned. Inline
  `style=` attributes are preserved (bleach `CSSSanitizer`, see Completed), but
  **bleach does not sanitize `<style>` element contents** — with `style`
  allowed it passes the raw CSS through (verified: `position:fixed`,
  `@import url(...)`, `expression(...)` all survive). Recovering class-based
  layout safely therefore needs a **hand-rolled tinycss2 stylesheet sanitizer**
  (parse rules, keep declarations via bleach's property allowlist, recurse
  `@media`, drop `@import`/`@font-face`/`url(...)`), plus XSS review — a focused
  effort, not a casual batch item, since it re-expands the sanitizer's attack
  surface for a partial fidelity gain.
- **Offline reading via service worker**: deliberately rejected for now (iOS
  has no background sync and evicts storage); revisit only if reading on a
  plane becomes a real need.

## Dependency alerts (Dependabot)

GitHub reports **9 open Dependabot alerts** (triaged 2026-09-04). All 9 are
npm packages in `package-lock.json`, and every one is a transitive dev
dependency of `vitest`, the JavaScript test harness. **None of them reaches
production.** The Cloud Run image installs `requirements.txt` with pip and
never runs npm, and `npm audit --omit=dev` reports 0 vulnerabilities. The
Python dependencies have no open alerts.

Installed today: `vitest` 2.1.9, `vite` 5.4.21, `esbuild` 0.21.5,
`postcss` 8.5.16, `nanoid` 3.3.15.

| # | Sev | Package (installed → fixed) | Advisory | Reachable here? |
|---|---|---|---|---|
| 3 | Critical | vitest 2.1.9 → 3.2.6 | [GHSA-5xrq-8626-4rwp](https://github.com/advisories/GHSA-5xrq-8626-4rwp) — Vitest UI server allows arbitrary file read and execute | **No.** Needs the UI server listening. `package.json` runs `vitest run` only and `@vitest/ui` is not installed. |
| 4 | High | vite 5.4.21 → 6.4.3 | [GHSA-fx2h-pf6j-xcff](https://github.com/advisories/GHSA-fx2h-pf6j-xcff) — `server.fs.deny` bypass via Windows alternate paths | **No.** Windows-only, and no Vite dev server is ever started. |
| 8 | High | nanoid 3.3.15 → 3.3.16 | [GHSA-28wg-ghj8-5hjv](https://github.com/advisories/GHSA-28wg-ghj8-5hjv) — non-secure generators loop indefinitely on negative size | **No.** Needs an attacker-controlled `size` argument inside build tooling. |
| 10 | High | nanoid 3.3.15 → 3.3.18 | [GHSA-2v37-7h3g-55p8](https://github.com/advisories/GHSA-2v37-7h3g-55p8) — custom generators loop indefinitely when size is zero | **No.** Same reasoning as #8. |
| 6 | High | postcss 8.5.16 → 8.5.18 | [GHSA-r28c-9q8g-f849](https://github.com/advisories/GHSA-r28c-9q8g-f849) — `sourceMappingURL` path traversal discloses arbitrary `.map` files | **No.** Nothing feeds untrusted CSS through postcss; there is no CSS build step. |
| 9 | Medium | postcss 8.5.16 → 8.5.23 | [GHSA-fxqj-rqcc-2cmp](https://github.com/advisories/GHSA-fxqj-rqcc-2cmp) — incomplete fix of the above | **No.** Same reasoning as #6. |
| 5 | Medium | vite 5.4.21 → 6.4.3 | [GHSA-v6wh-96g9-6wx3](https://github.com/advisories/GHSA-v6wh-96g9-6wx3) — `launch-editor` leaks NTLMv2 hashes via UNC paths | **No.** Windows-only. |
| 2 | Medium | vite 5.4.21 → 6.4.2 | [GHSA-4w7w-66w2-5vf9](https://github.com/advisories/GHSA-4w7w-66w2-5vf9) — path traversal in optimized-deps `.map` handling | **No.** Dev-server-only; no listening dev server. |
| 1 | Medium | esbuild 0.21.5 → 0.25.0 | [GHSA-67mh-4wv8-2f99](https://github.com/advisories/GHSA-67mh-4wv8-2f99) — any website can query the dev server and read the response | **No.** Dev-server-only; `vitest run` transforms in-process without listening on a port. |

**Verdict: no live exposure, so no urgency.** The value of fixing is a clean
alert list, not risk reduction. Do it as a small chore branch when convenient.

**Fix plan** (`chore/npm-dev-dep-alerts`, ~30 min):

1. `standardize-node-envs.sh install . -- --save-dev vitest@latest` (never a
   bare `npm install`, which replaces the `node_modules` symlink with a real
   directory on Drive). `vitest` 5.0.0 is current and pulls `vite` 7 +
   `esbuild` 0.25+, clearing alerts #1–#5. Node v26.8.1 satisfies its
   `engines` (`>=26.0.0`).
2. `npm audit fix` for the remaining transitive `nanoid` and `postcss` pins
   (#6, #8, #9, #10). These are non-breaking.
3. Run `npm test` and confirm the suite still passes. Migration risk is
   minimal: one test file (`tests/js/random-nav.test.js`), one test, using
   only the public `describe`/`it`/`expect` API and a `jsdom` environment.
4. Confirm `npm audit` reports 0, and that the alerts close on GitHub.

**Related hygiene, worth doing in the same branch:**

- **Add `.github/dependabot.yml`** so npm and pip updates arrive as grouped
  weekly PRs instead of accumulating as raw alerts. Group dev dependencies
  into a single PR to keep the noise down.
- **Add `node_modules`, `package.json`, and `package-lock.json` to
  `.dockerignore`.** The image never installs npm packages, but `COPY . .`
  currently pulls the manifests (and a dangling `node_modules` symlink) into
  it. Excluding them keeps the JS tree provably out of production and makes
  future alerts obviously irrelevant to the deployed artifact.

## Known Issues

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
  send-free. Managed via `gcloud beta monitoring policies`.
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
- [x] **Custom domain** `readlater.rahulragunathan.com` (2026-07-12, ops): Cloud
  Run **direct domain mapping** (free, auto-managed TLS), `readlater` CNAME →
  `ghs.googlehosted.com` at Squarespace, `APP_BASE_URL` cut over and the new
  `/oauth2callback` registered in the OAuth client. Also (separate project):
  `merrygoround.rahulragunathan.com` → a Google Form via a Squarespace 302
  forward.
- [x] **ROADMAP-cleanup batch** (2026-07-12, `chore/roadmap-cleanup`):
  - **#3 Per-item bulk fallback** — a 400 from one stale/invalid id no longer
    fails the whole `batchModify`; it falls back to per-message modify via the
    batch endpoint so valid ids still apply.
  - **#5 Reject non-Gmail `/message/<id>`** — a route guard 404s non-hex ids
    (relative-URL junk like `spacer.gif`) before any API call, killing the
    stray 400s / error pages.
  - **#2 Skip re-consent** — `prompt=consent` only when no refresh token is
    stored; repeat sign-ins use `select_account`, and `_save_credentials`
    preserves the stored refresh token so silent refresh keeps working.
  - **#1 Sign out everywhere** — persisted session epoch (its own GCS
    object/local file), stamped at login, checked by the gate; a
    `POST /logout-all` button bumps it to invalidate every device's session.
  - **#6 Folder count badges** — verified already handled: `renderEmailsHeader`
    live-updates the emails-section count after bulk ops; subfolder counts
    don't change from bulk ops on the current folder.
  - **#7 Artifact Registry cleanup** — cleanup policy on
    `cloud-run-source-deploy` keeps the 5 most recent images and prunes any
    older than 30 days.
