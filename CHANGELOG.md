# Changelog

All notable changes to this project are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.6] - 2026-12-22

### Changed

- KI-39 and KI-40 filed from a security review of the whole repo: a small
  hostile email can stall or restart the app, and a copied session cookie can
  be renewed forever. The session docs now say what the 7-day limit covers.
- ENH-04 recommends `Referrer-Policy: same-origin`. Its earlier advice,
  `no-referrer`, would have made every HTTPS POST fail the CSRF check.

## [1.2.5] - 2026-12-22

### Changed

- GitHub tags each release when its pull request merges, through a workflow shared from the
  `dev-setup` repo.

## [1.2.4] - 2026-12-07

### Changed

- ENH-12 filed: a persistent store of the newsletters, hybrid search over
  them and an MCP endpoint. The Firestore sync worker that "Decisions taken
  and not taken" had deferred moves into it, because search gives it a new
  reason; the FastAPI port stays deferred.

## [1.2.3] - 2026-12-06

### Added

- CI. A GitHub Actions workflow runs `pytest` and `black --check` on the
  Python version the Dockerfile builds from, `npm test` on Node 24, and a
  container build with an import check, for every pull request and every push
  to `main`. `main` requires all three jobs to pass. Dependabot now also updates the workflow's actions, which are pinned
  by commit SHA. Closes ENH-08.

### Changed

- The test suite runs from a clean checkout with no `.env`: `tests/conftest.py`
  sets a test secret key before `config` loads.
- GitHub deletes a pull request's branch when it merges. Closes ENH-10.
- Dependencies are managed with uv. `pyproject.toml` replaces
  `requirements.txt` and `requirements-dev.txt`, and `uv.lock` pins every
  package, indirect ones included, with its hash. The container, CI and a local
  `uv sync` install exactly that set, so a redeploy of the same commit ships
  the same packages. The dev tools (pytest, pytest-mock, Black) are pinned
  exactly. Dependabot updates the lock.

## [1.2.2] - 2026-12-06

### Changed

- The repository is public. Secret scanning with push protection, private
  vulnerability reporting and CodeQL default setup (Python and
  JavaScript/TypeScript) are on, and pull requests merge by squash only.
  Dependabot security updates were already on. ENH-10 keeps only automatic
  branch deletion.
- The first CodeQL scan raised nine alerts, six of them in test code. All nine
  were dismissed as not exploitable, and
  [ENH-11](docs/ENHANCEMENTS.md#enh-11) records ways to rewrite the code so
  they do not arise.

## [1.2.1] - 2026-12-06

### Security

- The auth gate fails closed. The app refuses to start when its settings say
  it is internet-facing but `ALLOWED_USER_EMAIL` is missing or blank. Before,
  it served the mailbox to anyone with the URL. The signals are
  `TOKEN_GCS_BUCKET`, an `https` `APP_BASE_URL` (any case, surrounding space
  ignored), `SECURE_COOKIES`, a `HOST` that is not loopback, and Cloud Run's
  own `K_SERVICE`. The Dockerfile now sets `HOST=0.0.0.0`, which is what
  gunicorn binds, so any container run counts. There is no opt-out. An empty
  `HOST` now means loopback. Closes KI-22.
- `FLASK_DEBUG` is refused on a `HOST` that is not loopback, because Flask's
  debugger runs arbitrary Python for whoever reaches it.
- The JavaScript test tools move to vitest 5.1.2 and jsdom 30.1.3, which
  clears all 17 Dependabot alerts in their dependencies (`vite`, `undici`,
  `@vitest/mocker`, `source-map-js`). None of them shipped in the container.
  `package.json` now declares the Node range the new tree needs:
  22.22.2+, 24.15.0+ or 26+. Closes KI-28.

### Changed

- The repository is ready to go public. A code comment's example Tailscale
  address is now a documentation address, and the 1.0.0 note no longer names
  the live domain. History stays as it is: it holds no secret, and the
  reasons are under "Decisions taken and not taken" in `AGENTS.md`. Closes
  UNK-09.
- Roadmap entries from the release's external review: KI-32 (settings
  `Config` accepts that weaken the gate), KI-33 (the local server trusts any
  `Host`), KI-34 (error text can trigger the login alert), KI-35 (saved
  credentials lose their expiry), KI-36 (a malformed token record blocks
  recovery) and KI-37 (edge cases in the fail-closed start-up check). KI-12
  and KI-18 each gain a cause.
- `PORT` is documented as a setting you may change locally, in `AGENTS.md`
  and the `config.py` docstring as well as the README. Closes KI-38.

## [1.2.0] - 2026-12-06 — Personal-mode migration

### Added

- `scripts/deploy.sh`, a re-runnable setup and deploy for Cloud Run. One run
  enables the APIs in `scripts/required-apis.txt` and turns off the rest
  (asking first, never with `--force`). It creates the runtime and build
  service accounts, the hardened token bucket, the three secrets and the IAM
  bindings, deploys the service, and creates the login alert from
  `scripts/login-alert.json`. A rerun changes nothing that is already in
  place, and `--dry-run` prints every change without making it. Settings
  come from a git-ignored `deploy.env`, read as data; `deploy.env.example`
  is the template.
- `.gcloudignore`, which names the credential and settings files by their
  default names, with backups and variants, so a source deploy does not
  upload them. `.gitignore` and `.dockerignore` now exclude the same
  variants (`.env.*`, `deploy.env.*`, `token*.json`).
- Roadmap entries from the 2026-12-04 handoff:
  [UNK-09](docs/OPEN_QUESTIONS.md#unk-09) (personal identifiers before the
  repository goes public), [KI-28](docs/KNOWN_ISSUES.md#ki-28) (Dependabot
  alerts in the JavaScript test tools) and
  [ENH-10](docs/ENHANCEMENTS.md#enh-10) (repository settings). From the
  phase review: [KI-29](docs/KNOWN_ISSUES.md#ki-29) (edge cases in the
  deploy script's checks), [KI-30](docs/KNOWN_ISSUES.md#ki-30) (a refresh
  that cannot reach Google asks for a new sign-in) and
  [KI-31](docs/KNOWN_ISSUES.md#ki-31) (gaps in the OAuth-client replacement
  steps).

### Changed

- The app moves to a new Google Cloud project created in Google Auth Platform
  Personal mode. Only the account that created the project can sign in, and
  there is no consent-screen publishing and no 7-day token expiry to manage.
- The service runs as its own service account with no project-wide role, and
  builds run as a second one, replacing the default Compute account.
- The login alert matches only the app's own `login-event` lines in its
  stdout log.
- Locally, the app finds the OAuth client by Google's download name, a single
  `client_secret_*.json` in the working folder, when `CREDENTIALS_FILE` is
  unset. `start_app.sh` no longer checks for `credentials.json`.
- The project drops the "App" suffix: "Gmail Read Later" in docs, docstrings
  and the diagram, `gmail-read-later` in `package.json`, and the
  `GmailReadLater` repository name in links. Closes ENH-07.
- `docs/GMAIL_SETUP.md` describes Personal-mode set-up, and the README gains
  a "Deploy to Cloud Run" section. `docs/architecture.png` is re-rendered.
- Error pages and API errors now say what failed. An exhausted Gmail quota
  shows "Rate limit quota exceeded. Wait a minute and try again." Other
  messages say that Gmail is not responding, that Gmail cannot be reached, or
  that Gmail refused the request, with its HTTP status. Gmail's own error text
  is still never shown. A dropped connection, a DNS failure or a token
  refresh that cannot reach Google now gets its own message instead of the
  generic 500, on pages and API routes alike and while the app first
  connects to Gmail. A refresh that fails inside the sign-in check is the
  exception, filed as [KI-30](docs/KNOWN_ISSUES.md#ki-30). This closes the
  transport half of [KI-17](docs/KNOWN_ISSUES.md#ki-17).

### Removed

- `docs/CLOUD_RUN_DEPLOYMENT.md`. `scripts/deploy.sh` does what it described,
  the README carries the steps, and `docs/ARCHITECTURE.md` describes how the
  pieces fit.

### Fixed

- A Gmail 403 whose reason is a rate limit is now retried with backoff, like
  a 429. Gmail reports an exhausted per-user quota this way. The new project
  enforces a per-user limit of 6,000 query-cost units a minute, and fast
  folder browsing reached it: the 403 was treated as permanent and the page
  showed an error. This closes the rate-limit half of
  [KI-09](docs/KNOWN_ISSUES.md#ki-09).

## [1.1.9] - 2026-12-02

### Added

- Roadmap entries from a fresh review of the code:
  [KI-22](docs/KNOWN_ISSUES.md#ki-22) (the auth gate fails open without
  `ALLOWED_USER_EMAIL`), [KI-23](docs/KNOWN_ISSUES.md#ki-23) (Select All
  includes messages the sender filter hides),
  [KI-24](docs/KNOWN_ISSUES.md#ki-24) (nested retries and no request
  deadline), [KI-25](docs/KNOWN_ISSUES.md#ki-25) (a revoked refresh token
  leaves the app failing until restart), [KI-26](docs/KNOWN_ISSUES.md#ki-26)
  (an unknown label renders as an empty folder),
  [KI-27](docs/KNOWN_ISSUES.md#ki-27) (list-control edge cases),
  [ENH-08](docs/ENHANCEMENTS.md#enh-08) (CI) and
  [ENH-09](docs/ENHANCEMENTS.md#enh-09) (attachments and inline images).

### Changed

- The roadmap files follow the current `project-docs` templates. Every known
  issue now carries a Likelihood, a Path and an Area, and Steps To Reproduce;
  ROADMAP sorts by severity, then likelihood. Every `Where` field cites a
  greppable fragment instead of a line number, and `roadmap.py check` passes.
  The phase note left ROADMAP's Status section.
- [KI-07](docs/KNOWN_ISSUES.md#ki-07) re-rated from Medium to High: the blank
  body is silent, and auto-mark-as-read then marks the message read.
- [ENH-07](docs/ENHANCEMENTS.md#enh-07) re-rated from High to Low: a naming
  clean-up is tidying on the priority scale.
- [KI-10](docs/KNOWN_ISSUES.md#ki-10) records that the app's own bulk removals
  trigger the skipped-message drift, and its code excerpt matches the current
  `_load_message_page()`. [KI-20](docs/KNOWN_ISSUES.md#ki-20) and
  [UNK-03](docs/OPEN_QUESTIONS.md#unk-03) describe the code after
  `message-status.js` was extracted.
- [ENH-07](docs/ENHANCEMENTS.md#enh-07) no longer names machine-specific
  paths, and its counts match the repository.
- `.gitignore` ignores the whole `.claude/` folder.
- The project instructions file is now `AGENTS.md`, renamed from `CLAUDE.md`
  with no `CLAUDE.md` left behind, so Codex and Antigravity read it as well as
  Claude Code. Every reference follows it, including
  `tests/test_container_python_version.py` and the diagram source;
  `docs/architecture.drawio` is regenerated. The one link to `CLAUDE.md` in an
  earlier release (1.1.4's deploy-step note) now points at `AGENTS.md`, so it
  does not break; the prose in earlier releases still names the file it had
  then. `docs/architecture.png` is not re-rendered and still shows the old
  name.

### Fixed

- `docs/ARCHITECTURE.md` said a failed single-message write never clears the
  shared label counts. They are kept only after a definitive rejection (400,
  401, 403, 404), as the project instructions file and the code already said.

## [1.1.8] - 2026-09-14 — Python 3.14 and gunicorn 26

### Changed

- Container base image from `python:3.13-slim` to `python:3.14-slim`
  ([#1](https://github.com/rahulragunathan/GmailReadLaterApp/pull/1)). The
  suite passes on 3.14 and every runtime dependency resolves to a prebuilt
  `cp314` wheel, so the slim image still needs no compiler.
- `gunicorn` from 23.0.0 to 26.2.0, its ceiling moving from `<24.0.0` to
  `<27.0.0`
  ([#2](https://github.com/rahulragunathan/GmailReadLaterApp/pull/2)). The
  one feature removed across 24-26 is the `eventlet` worker, and this
  deployment runs `gthread`. The other breaking changes in 26.0.0 are stricter
  request parsing, listed under Security. 26.1.0 also stops a reparented
  non-worker child from being mistaken for a failed worker, which could halt a
  server running as PID 1 in a container.
- Dependency floors in `requirements.txt` and `requirements-dev.txt` raised
  to the versions the existing ranges already resolved to
  ([#2](https://github.com/rahulragunathan/GmailReadLaterApp/pull/2)). These
  pin what is installed rather than change it.
- `docs/ARCHITECTURE.md`, `README.md` and `CLAUDE.md` now name 3.14 as the
  Python version, following the base image. The two decoding failures
  [KI-07](docs/KNOWN_ISSUES.md#ki-07) cites were re-checked on 3.14 and still
  occur.
- `CLAUDE.md` describes the new landing route. `main` is now protected, so a
  release lands by squash-merged pull request instead of a local merge.

### Added

- `tests/test_container_python_version.py`, which reads the Dockerfile's
  `FROM` line as the source of truth and fails when the three docs repeating
  that version drift from it. The 3.14 bump touched only the Dockerfile and
  left all three stale, with nothing to catch it.

### Security

- gunicorn 26 adds RFC 9110/9112 request-target and header validation, and
  26.2.0 fixes an HTTP/2 flaw that let an untrusted client forge WSGI environ
  entries. That fix is unreachable here — `http2_cleartext` defaults to `off`
  and the app does not enable it — but the HTTP/1.1 hardening applies to
  every request. A malformed target, such as asterisk-form outside `OPTIONS`,
  now gets a 400.

## [1.1.7] - 2026-09-06 — Legacy cruft removed

### Added

- Tests pinning the HTML no-cache response headers and their scoping to HTML
  (`test_html_responses_are_never_cached`,
  `test_static_files_are_still_cacheable`). `add_header` had set them since
  the beginning with nothing asserting it.

### Removed

- The three `<meta http-equiv>` cache tags from `base.html`. Browsers ignore
  `Cache-Control`, `Pragma` and `Expires` in meta form, so they read as a
  second layer of cache control that never existed. `add_header` sets the
  real response headers, and the new tests hold that behavior.
- Dead CSS from the pre-hierarchy "groups" UI: `.header-content`,
  `.groups-grid`, `.group-card`, `.group-icon`, `.group-name`, `.group-count`,
  `.messages-list`, `.btn-random` and their hover and responsive overrides. No
  template or script referenced them; the live sender grouping uses the
  separate `.sender-group-*` rules.
- `static/icons/ICONS_NEEDED.md`, a pre-implementation checklist asking for
  icons that all exist, with an ImageMagick recipe superseded by
  `docs/make_icons.py`. README now points at `static/manifest.json` for the
  sizes.

## [1.1.6] - 2026-09-06 — Failures reported as failures

### Fixed

- Single-message actions no longer report success when Gmail rejected them
  (KI-01). `_modify_message()` caught every exception and returned `False`,
  which all five routes discarded, so a failed delete answered
  `{"success": true}` and the card disappeared from a folder that still held
  the message. The wrapper now lets the failure through: a transient error
  reaches `@retry_with_backoff` and is retried, and a persistent one reaches
  the route as a 502. `add_label()` and `remove_label()` raise `NotFoundError`
  (404) when the label name cannot be resolved, instead of returning `False`.
- A failure to list a label's messages no longer renders as an empty folder
  (KI-02). `get_label_messages()` converted every exception into `[]`, which
  is exactly what a genuinely empty label looks like, and hid the error from
  the retry decorator. An empty list now means what it says — a label with no
  messages, or no such label — and an API failure raises instead, so the page
  shows a real error. (A revoked
  token still reaches that error page rather than redirecting to
  `/authorize`; re-authorizing on credential failure is
  [KI-17](docs/KNOWN_ISSUES.md#ki-17).)
- A failed status lookup is no longer reported as "read, not saved" (KI-04).
  `_get_message_labels()` returned `[]` on any error, which both callers read
  as a definite answer. The new `get_message_status()` derives both fields
  from one fetch — the route previously asked Gmail twice, so the two answers
  could describe different snapshots — and lets failures surface as a 502.
- The message page no longer marks a message as read after a status lookup
  that failed. The auto-mark timer ran off a defaulted `is_read: false`, so a
  failed lookup silently wrote to Gmail three seconds later. The timer is now
  armed only when the status actually loaded and reported the message unread,
  and a failed load or refresh labels both toggles "Status unavailable" and
  leaves them disabled rather than leaving them clickable with stale state.

### Changed

- Gmail failures reaching an API route are translated into the existing
  `GmailAPIError` (502) instead of falling through to the generic 500
  handler, so one exception class decides that status code. This covers
  `HttpError`; non-HTTP transport failures still return 500, which
  [KI-17](docs/KNOWN_ISSUES.md#ki-17) tracks with the rest of the status
  mapping.
- A failed single-message write now keeps the shared label counts only when
  Gmail definitively rejected it (400, 401, 403, 404), since nothing changed
  and evicting every label's counts would only amplify refetches during an
  outage. Every other failure — 5xx, 429, a 408 timeout, a dropped
  connection — may have been applied before the response was lost, so the
  counts are dropped rather than served stale.
- `get_label_messages()` lost its `recursive` parameter and the descendant-
  walking branch behind it. Nothing had ever called it with `recursive=True`,
  and once failures propagate, its self-call would have nested one retry loop
  inside another — up to 16 requests against a single failing child label.
- The message page's status logic moved from an inline script in
  `templates/message.html` to `static/js/message-status.js`, where it is
  covered by the vitest suite.

## [1.1.5] - 2026-09-06 — Dependency alerts cleared

### Security

- Cleared all nine open Dependabot alerts (ENH-02). Every one was a transitive
  dev dependency of the JavaScript test harness, so none was reachable from
  the deployed app: the Cloud Run image installs `requirements.txt` with pip
  and never runs npm. Bumping `vitest` 2.1.9 → 5.0.0 and `jsdom` 25 → 30
  carried `vite` to 8.2.2, `postcss` to 8.5.28 and `nanoid` to 3.3.18, and
  dropped `esbuild` from the tree entirely. `npm audit` now reports 0
  vulnerabilities and the 21 JavaScript tests pass unchanged — vitest 5 needed
  no migration.

### Added

- `.github/dependabot.yml`. Updates for pip, npm and the Docker base image now
  arrive as grouped weekly pull requests instead of accumulating as raw
  alerts, so an alert that does matter is visible rather than buried. Each
  ecosystem declares two groups, because a `groups` block covers version
  updates only unless `applies-to` says otherwise; without the second one,
  security fixes would still open a pull request per advisory.

### Changed

- `.dockerignore` now excludes `node_modules`, `package.json`,
  `package-lock.json`, `vitest.config.js` and `.github/`. The image never
  installed npm packages, but `COPY . .` was pulling the manifests and the
  linked `node_modules` tree into it.

## [1.1.4] - 2026-09-06 — Deploy in the release process

### Changed

- A Cloud Run deploy is now the last step of the release process, after the
  tag and branch cleanup, and the footer version is how the deploy is
  verified. Documented in
  [AGENTS.md](AGENTS.md#repository-conventions) and
  [docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md#redeploying-after-code-changes),
  with the warning that `--source .` ships the working directory rather than
  the tag.

## [1.1.3] - 2026-09-06 — Version in the footer

### Added

- Every page now ends with a footer reporting the running version, e.g.
  `Gmail Read Later v1.1.3`. The number comes from `__version__` in
  `config.py`, which the app exposes to templates as `app_version`. Cutting a
  release means bumping that constant:
  `test_version_matches_newest_changelog_release` compares it with the newest
  released heading in this file and fails on drift, so a stale footer cannot
  reach production quietly.

### Changed

- The navigation bar's sign-out control reads **Sign Out** rather than
  "Sign out", matching the "Sign Out All Devices" button beside it. Both
  appear only when the auth gate is on.
- `docs/MOCKUPS.md` gained a "Common chrome" section. The per-page mockups
  draw the navigation bar alone, so neither the sign-out controls nor the new
  footer appeared anywhere in that reference.

## [1.1.2] - 2026-09-06 — Markdown lint clean

### Fixed

- Every Markdown file in the repository now passes `markdownlint-cli2` against
  the global config: blank lines around headings, lists and fenced blocks, a
  language on every fence, bare URLs wrapped in angle brackets, and table
  delimiter rows in one consistent compact style. 195 findings across 11 files,
  none of which changed a sentence.
- One finding was a real rendering defect rather than style. In
  `docs/ARCHITECTURE.md` a wrapped line began `+ counts batch + list …`, which
  Markdown parses as a list item, so the sentence broke mid-paragraph into a
  stray bullet. Reflowed so the `+` no longer starts a line.

## [1.1.1] - 2026-09-06 — Login-alert documentation

### Added

- `docs/CLOUD_RUN_DEPLOYMENT.md` step 6 documents the login-alert tripwire:
  the Logs Explorer filter it matches, the alerting policy as an applyable
  JSON file, and why the rate limit, auto-close and severity are set as they
  are. The alert has run since July 2026 but existed only in the Cloud console,
  so it could not be rebuilt from the repository.

## [1.1.0] - 2026-09-06 — Newsletter CSS via sandboxed iframe

### Added

- Newsletter CSS now survives (ENH-01). The email body renders inside a
  sandboxed `srcdoc` iframe, so `<style>` blocks and inline styles pass through
  and newsletters that lay out with CSS classes render as their authors
  intended. Scope isolation comes from the browser's document boundary rather
  than from parsing CSS, so no stylesheet sanitizer is needed.
- `static/js/message-frame.js` sizes the iframe to its content, measuring the
  taller of `body` and `documentElement` and re-measuring as late images
  arrive. The applied height is capped: the frame is sized from content an
  email controls, and without a ceiling `body{height:10000000px}` would make
  the page ten million pixels tall.
- Every email link is rewritten to `target="_blank" rel="noopener noreferrer"`,
  overriding whatever the email asked for. The sandbox carries
  `allow-popups-to-escape-sandbox`, so an opened tab would otherwise keep a
  `window.opener` handle on a frame that is same-origin with the app — enough
  to navigate the app's own tab to a phishing page. Fragment-only anchors are
  left alone so a newsletter's table of contents still scrolls.
- `frame-src 'self'` in the Content-Security-Policy, declared for
  explicitness. It gates nothing: a `srcdoc` iframe inherits this document's
  policy rather than being matched against `frame-src`.

### Fixed

- **KI-03** — email `class` and `id` attributes no longer select the app's own
  CSS. Previously `<div class="loading-overlay active">` in a message rendered
  a full-screen, fixed, `z-index: 9999` panel over the app with attacker
  content inside it and the real URL still in the address bar. The iframe
  document never loads the app's stylesheet, so those class names now match
  nothing.
- An `<img src>` must be an absolute `http(s)` URL. A `srcdoc` document
  resolves relative URLs against the parent and, being same-origin, sends the
  session cookie, so `<img src="/authorize">` in an email fired an
  authenticated request at the app on open. This closes the relative and
  protocol-relative half of **KI-06**; absolute URLs naming the app's own
  origin and `url()` inside CSS remain open, and the entry is rescoped
  accordingly rather than closed.

### Changed

- The bleach `Cleaner` is built per call rather than shared at module level. It
  owns a stateful html5lib parser and is not thread-safe: across gunicorn's
  eight threads a shared instance both crashed and returned one message's body
  to another request. Construction measures ~0.1 ms against a path that has
  already waited on the Gmail API.
- Inline `style=` declarations pass through unfiltered instead of being checked
  against bleach's property allowlist. A rogue `position: fixed` cannot escape
  the frame, so the filtering bought nothing and cost newsletter fidelity.
- Documentation: the `<style>`-stripping claims in `README.md`, `CLAUDE.md` and
  `docs/ARCHITECTURE.md` are replaced by the iframe design, and `CLAUDE.md`
  gains the sandbox invariant, the two rejected sanitizer implementations, the
  rejected `<base href>` approach, and the accepted residual risk of passing
  CSS through.

### Removed

- `docs/superpowers/`. Its design spec was the last backward-looking document
  outside the CHANGELOG; its rationale now lives in `CLAUDE.md`, which keeps
  one fact in one place.

## [1.0.2] - 2026-09-05 — Setup hygiene

### Changed

- `start_app.sh` no longer touches `.venv` at all. It checks
  `credentials.json` and `.env`, then runs `python app.py` against whatever
  environment is active. Creating and activating that environment is a manual
  step, documented in the README.
- Setup documentation is now generic, for a public audience: a standard
  `python3 -m venv .venv` plus `pip install`, and `npm install` for the
  JavaScript harness. The 1.0.1 docs described the maintainer's own
  machine-specific layout — a virtualenv outside the repository with `.venv`
  as a symlink, driven by helper scripts nobody else has. `CLAUDE.md` now
  records that machine-specific conventions stay out of this repository.
- `get_message_summaries()` takes `messages: List[Dict]`, not
  `message_ids: List[str]` (ENH-05). It has always required Gmail message
  resources — every caller passes the list straight from `messages.list`, and
  the body subscripts `msg["id"]` — so the old annotation promised a caller
  they could pass bare ids and would earn them `TypeError: string indices must
  be integers`. A signature test pins the contract, since an annotation cannot
  fail at runtime.

## [1.0.1] - 2026-09-04 — Workflow adoption

### Added

- `CHANGELOG.md`, with the baseline release below reconstructed from the old
  ROADMAP's "Completed" ledger.
- `docs/KNOWN_ISSUES.md`, `docs/ENHANCEMENTS.md` and `docs/OPEN_QUESTIONS.md`,
  seeded from the first external review of the repository (Codex `gpt-5.6-sol`
  and Gemini `gemini-3.1-pro-high`): 21 known issues, 5 enhancements, 7 open
  questions, each rated and detailed enough to start from cold.
- "Repository Conventions", "External Constraints" and "Decisions Taken and Not
  Taken" sections in `CLAUDE.md`, recording the default branch and landing
  path, the Advanced Protection and consent-screen constraints, and the six
  ideas that were considered and set aside.
- `LICENSE` — MIT. This settles UNK-02, which asked whether the repository
  should carry one; without a licence file the default was all rights
  reserved, which did not match the README.
- A standing rule that security-related items are rated at least High,
  recorded in `CLAUDE.md` and in the rating tables of `docs/KNOWN_ISSUES.md`
  and `docs/ENHANCEMENTS.md`. Applying it moved KI-05, KI-06, KI-12, KI-13,
  KI-14, KI-15, KI-18 and KI-21 from Medium or Low to High, and ENH-02, ENH-03
  and ENH-04 to High priority.

### Changed

- Moved `ROADMAP.md` and `ARCHITECTURE.md` into `docs/`, leaving `README.md`,
  `CLAUDE.md`, `CHANGELOG.md` and `LICENSE` at the root, and fixed every
  inbound link.
- Renamed `docs/cloud-run-deployment.md` to `docs/CLOUD_RUN_DEPLOYMENT.md`, so
  every doc under `docs/` now follows the `ALL_CAPS.md` convention.
- Rewrote `docs/ROADMAP.md` as a pointer index over the three supporting files.
- Rewrote `README.md` and `docs/GMAIL_SETUP.md` against
  the code as it stands: the OAuth client must be a **Web application** client
  because the app uses the redirect flow, the consent screen must be published
  to production or refresh tokens expire weekly, and the environment is uv plus
  a `~/Python-Envs` symlink rather than `python3 -m venv`.
- `start_app.sh` now refuses to run rather than creating a real `.venv`
  directory inside the Drive-synced repository, and points at
  `standardize-python-envs.sh`.
- Expanded the `config.py` module docstring to cover all 17 environment
  variables it reads, split into local and deployment-only.

### Removed

- `docs/QUICKSTART.md`. Its setup steps duplicated the rewritten README almost
  line for line, and its verification checklist moved into README's Usage
  section. One fact, one place.
- `docs/FABLE5.1_SANITY_CHECK_REVIEW.md`. Its findings became the roadmap
  files, its rejected approaches became CLAUDE.md's "Decisions taken and not
  taken", and its plan for the `<style>` work became ENH-01 in full.

### Fixed

- Documentation that contradicted the code: `./start.sh` (the script is
  `start_app.sh`), a `logs/` directory that is never created, a
  `GET /label/<label_name>` route that does not exist, "labels are cached per
  request" when the label cache is process-wide and never expires, "the
  consent screen re-appears on each sign-in" when the flow sends
  `prompt=select_account`, an exempt-endpoint list omitting `/logout`,
  Python 3.8 as the supported version, and advice never to deploy the app to a
  server in a repository that documents its Cloud Run deployment.

## [1.0.0] - 2026-07-12 — Baseline

The state of the app when it entered the phase workflow: a working
single-user Gmail reader, deployed to Cloud Run on a custom domain, with a
batched Gmail transport, an app-level auth gate and a login tripwire.

### Added

- Hierarchical label browsing (`Media Archive`) and a flat `Read Later`
  list, with breadcrumbs, sorting, sender grouping, multi-select and bulk
  actions.
- Message view with sanitized HTML rendering, auto-mark-as-read, read/unread
  and Read Later toggles, and trash.
- Random email picker. Opening a message from Random saves the navigation
  context so Back returns to the folder it came from.
- Batched Gmail transport: message summaries and label counts fetch through
  the Gmail batch HTTP endpoint in chunks of `BATCH_CHUNK_SIZE` (10); bulk
  label changes use the native `batchModify`; bulk trash sends individual
  `trash()` calls through the batch endpoint.
- TTL caching (`CacheStore`) for message details, summaries and label counts,
  invalidated after every modification.
- Lazy loading: hierarchy views render the first `MESSAGES_PER_PAGE` messages
  and fetch the rest on scroll.
- Cloud Run deployment: gunicorn container, `APP_BASE_URL`-driven OAuth
  redirect, OAuth token in GCS (`GcsTokenStore`), `credentials.json` and
  `FLASK_SECRET_KEY` from Secret Manager, thread-safe per-request Gmail
  transport. See [docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md).
- App-level auth gate (`ALLOWED_USER_EMAIL`): every route requires a session
  signed in as the owner, and the OAuth callback verifies which account was
  authorized before saving a token.
- Session lifecycle: `POST /logout`, a 7-day cookie lifetime, session
  rotation on login, and `POST /logout-all` which bumps a persisted session
  epoch to invalidate every device.
- Structured `login-event` log line on every sign-in, backing a Cloud
  Monitoring log-based alert that emails the owner.
- Security response headers on every response: CSP with a per-request
  `script-src` nonce, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`.
- Inline CSS sanitization through `bleach[css]`, so safe newsletter styling
  survives.
- PWA support: manifest, maskable icons, install as a standalone app.
- A custom domain through a Cloud Run direct domain mapping with
  auto-managed TLS.
- Test suites: pytest with the Gmail API faked at the HTTP boundary
  (`HttpMockSequence` + static discovery), and vitest + jsdom for the
  client-side JavaScript.

### Changed

- Repeat sign-ins use `prompt=select_account`; `prompt=consent` is sent only
  when no refresh token is stored, so the consent screen no longer reappears
  on every login.
- `BATCH_CHUNK_SIZE` reduced from 40 to 10 with per-item 429/5xx re-batching,
  because Gmail caps per-user batch concurrency.
- Sender grouping keys on the display name only, so one sender using several
  addresses forms a single group.
- App-imposed table cell borders removed, so newsletters render natively.
- `X-Forwarded-Host` is no longer trusted; only `X-Forwarded-Proto` is.

### Fixed

- A stale or invalid message id in a bulk operation no longer fails the whole
  `batchModify`: it falls back to per-message modify through the batch
  endpoint so the valid ids still apply.
- `/message/<id>` rejects non-hex ids before any API call, so relative-URL
  junk such as `spacer.gif` no longer produces stray 400s.
- Transient `messages.get` failures retry instead of being swallowed by an
  internal catch-all, and a persistent failure raises an error page rather
  than rendering an empty shell.

## Reference

[Unreleased]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.6...HEAD
[1.2.6]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.5...v1.2.6
[1.2.5]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.4...v1.2.5
[1.2.4]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.3...v1.2.4
[1.2.3]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.2...v1.2.3
[1.2.2]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.9...v1.2.0
[1.1.9]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.8...v1.1.9
[1.1.8]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.7...v1.1.8
[1.1.7]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.6...v1.1.7
[1.1.6]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.5...v1.1.6
[1.1.5]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.4...v1.1.5
[1.1.4]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.0.2...v1.1.0
[1.0.2]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/rahulragunathan/GmailReadLater/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/rahulragunathan/GmailReadLater/releases/tag/v1.0.0
