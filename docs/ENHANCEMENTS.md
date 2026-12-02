# Enhancements

Candidate work, highest priority first. [ROADMAP.md](ROADMAP.md) carries the
one-line index; this file carries enough detail to pick an item up without
digging.

Each entry has a stable ID. Use it in branch names (`feature/enh-01-<slug>`)
and in the CHANGELOG entry that closes it. How an entry enters, ships or is
dropped is in [ROADMAP.md](ROADMAP.md). IDs are never reused.

## Priority

Priority is about value, not urgency. Effort is a rough estimate: hours, or
days.

| Level | Means |
| ------- | ------- |
| **High** | Closes a gap hit during real use. |
| **Medium** | Worth doing when the area is already open. Removes a sharp edge or a duplication. |
| **Low** | Tidying. Do it while passing through. |

**Anything security-related is rated at least High**, the same floor
[KNOWN_ISSUES.md](KNOWN_ISSUES.md) applies. A security enhancement is not
optional tidying just because nothing is broken yet.

---

<a id="enh-03"></a>

## ENH-03 — Bind pending OAuth flows to the session

**Priority:** High · **Effort:** ~2 hours
**Where:** [gmail_auth.py](../gmail_auth.py) — `_MAX_PENDING_FLOWS = 10`, [gmail_auth.py](../gmail_auth.py) — `del self._flows[oldest]` · **Regression Net:** `tests/test_app_routes.py`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What It Is

Pending OAuth flows live in one process-wide dict capped at ten, evicting the
oldest:

```python
    _MAX_PENDING_FLOWS = 10
...
        with self._flows_lock:
            # Bound the map: drop the oldest pending flow if at capacity
            if len(self._flows) >= self._MAX_PENDING_FLOWS:
                oldest = next(iter(self._flows))
                del self._flows[oldest]
            self._flows[state] = flow
```

`/authorize` is in `AUTH_EXEMPT_ENDPOINTS`, as it must be, so anyone who knows
the deployed URL can reach it. Ten requests evict every pending flow, including
the owner's. Key the pending flow to the session instead, so one visitor cannot
displace another's.

### Why It Matters

The consequence is narrow: an anonymous visitor can make the owner's sign-in
fail with "OAuth sign-in could not be matched" if they hit `/authorize` ten
times inside the owner's consent window. Nothing is disclosed and no session is
forged. It is a nuisance that would be hard to diagnose from the symptom.

It is also reachable without an attacker on the network: an email carrying ten
`<img src="https://<app-host>/authorize">` tags does the same thing from the
owner's own browser. See [KI-06](KNOWN_ISSUES.md#ki-06).

### Notes For The Work

The `state` value already ties the callback to the flow. Storing the flow
against the session, or storing the state in the session and rejecting a
callback whose state is not the session's, removes the shared dict as the
contended resource. The session is already rotated on login
(`session.clear()`), so check the ordering: the pending state must survive the
redirect to Google but must not survive the rotation. The callback already
validates `state` against the session for login-CSRF, so most of the plumbing
exists.

---

<a id="enh-04"></a>

## ENH-04 — Block remote images by default

**Priority:** High · **Effort:** ~2 days
**Where:** [gmail_manager.py](../gmail_manager.py) — `def sanitize_html(`, [templates/message.html](../templates/message.html) — `sandbox="allow-same-origin`, [app.py](../app.py) — `response.headers["Referrer-Policy"]`
**Source:** Fable 5.1 sanity-check review, 2026-09-02

### What It Is

Newsletters embed tracking pixels. Opening a message in this app fetches them,
which tells the sender the message was read, when, and from roughly where.
Two ways to stop it, in ascending cost:

1. Rewrite `<img src>` to a placeholder and add a "load images" control on the
   message page. Cheap, and it is what mail clients do.
2. Proxy images through the app so the sender sees only the server. More
   faithful rendering, but it makes the app an open fetcher of
   attacker-supplied URLs.

### Why It Matters

The leak is real, and it is wider than the pixel: `Referrer-Policy` is
`strict-origin-when-cross-origin`, so an HTTPS tracker also learns the origin of
this private app. The gain is still small for one person reading newsletters
they subscribed to, and option 2 buys an SSRF surface that would need real care:
URL scheme and host allowlisting, redirect limits, response size caps, no
access to link-local or private ranges.

Option 1 is the version worth having if this is ever done. Setting
`Referrer-Policy: no-referrer` is a one-line change worth making either way.

**This must cover CSS, not just `<img>`.** The sandboxed iframe passes
`<style>` blocks and inline styles through unparsed, so `background:url(...)`,
`cursor:url(...)` and `@font-face` are all fetch points an `<img src>` rewrite
never sees. CSS is also a *better* tracker than an image: a conditional rule
reports client characteristics rather than just the open:

```css
@media (prefers-color-scheme: dark) { body { background: url(https://t/dark) } }
@media (max-width: 700px)           { body { background: url(https://t/narrow) } }
```

Each fetch tells the sender the reader's theme or viewport. An implementation
that stops at `<img>` would leave the wider channel open while appearing to
close the feature.

### Notes For The Work

`sanitize_html` already allow-lists attributes and carries an `img` `src`
predicate (`_img_attribute_allowed`), so rewriting `src` is a small change
there. The CSP would need `img-src` narrowing to match. Keep the placeholder's
dimensions from the original `width`/`height` so the layout does not jump when
images load.

The CSS half needs a URL policy applied to stylesheet and inline-style text,
which is the one piece of CSS parsing the iframe design otherwise avoids. Since
[KI-06](KNOWN_ISSUES.md#ki-06) needs to walk CSS `url()` for the same reason
(to stop email URLs reaching the app's own origin), do the two as one pass with
a single URL policy serving both privacy and same-origin protection. Blocking
images also removes the trigger for [KI-20](KNOWN_ISSUES.md#ki-20).

---

<a id="enh-08"></a>

## ENH-08 — Run the test suites in CI on every pull request

**Priority:** High · **Effort:** ~2 hours
**Where:** [.github/dependabot.yml](../.github/dependabot.yml) — `package-ecosystem: pip`, [README.md](../README.md) — `npm test                # JavaScript` · **Regression Net:** `pytest`, `npm test`
**Source:** in-session code review, 2026-12-02

### What It Is

A GitHub Actions workflow that runs `pytest` and `npm test` on every pull
request and every push to `main`, and a branch-protection rule on `main` that
requires it to pass. Include `black --check` on the Python files, since the
project already formats with Black.

### Why It Matters

`main` is protected and every change lands by pull request, but nothing runs
the tests on those pull requests. Dependabot opens grouped weekly updates for
pip, npm and the Docker base image, and two of them (the Python 3.14 base image
and the 12-package Python group) were merged for 1.1.8 with the suite run by
hand. As updates keep arriving weekly, a manual run is the only thing between
a breaking dependency and the deployed app.

There is a smaller gap on a fresh clone: `pytest` cannot collect without a
`.env`, because `config.py` raises at import when neither `FLASK_SECRET_KEY`
nor `FLASK_DEBUG=true` is set. Observed on 2026-12-02: five collection errors
ending in `ValueError: FLASK_SECRET_KEY environment variable is required in
production.` The README's set-up creates `.env` first, so the documented path
works, but CI starts from a clean checkout.

### Notes For The Work

- Set `FLASK_DEBUG=true` (or a throwaway `FLASK_SECRET_KEY`) in the workflow's
  `env`, or set it in `tests/conftest.py` before `config` is imported so a bare
  `pytest` works anywhere. The second is better: it fixes contributors too.
- Pin the Python version to the Dockerfile's `FROM` line.
  `tests/test_container_python_version.py` already treats that line as the
  source of truth.
- Use `npm ci`, not `npm install`, so the lockfile decides the JS tree.
- The suites need no network: Gmail is faked at the HTTP boundary.
- Once the workflow is green, add it as a required status check on `main`.

---

<a id="enh-07"></a>

## ENH-07 — Drop the "App" suffix: rename everything to GmailReadLater

**Priority:** High · **Effort:** ~half a day, +1 day with the GCP migration
**Where:** [README.md](../README.md) — `git clone git@github.com:rahulragunathan/GmailReadLaterApp.git`, [CHANGELOG.md](../CHANGELOG.md) — `[Unreleased]: https://github.com/rahulragunathan/GmailReadLaterApp/compare`, [package.json](../package.json) — `"name": "gmail-read-later-app"`, [build_architecture_diagram.py](build_architecture_diagram.py) — `"Gmail Read Later App — Architecture"`, [CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md) · **Regression Net:** `pytest`, `npm test`
**Source:** owner request, 2026-09-06

### What It Is

The running app already calls itself "Gmail Read Later": `templates/base.html`
sets that page title and `static/manifest.json` installs the PWA under that
name. The `App` suffix survives only in the names *around* the code: the
GitHub repository, the working folder, the docstrings, and the Google Cloud
project.

No module, class, function, route or template carries the name, so the rename
changes no behaviour and needs no test changes. What makes it more than a
find-and-replace is that the name is spread across three tiers with very
different costs.

**Tier 1 — inside the repository. Mechanical, about 45 lines.**

| Form | Count | Where |
| ------ | ------- | ------- |
| `Gmail Read Later App` / `Gmail Read Later application` | ~21 | Module docstrings (`app.py`, `config.py`, `logger.py`, `exceptions.py`, `tests/conftest.py`), a startup log line in `app.py`, the `Dockerfile` comment, `start_app.sh`, the diagram generator, and the heading or first line of README, CLAUDE.md, ARCHITECTURE.md and MOCKUPS.md |
| `GmailReadLaterApp` | ~20 | The clone and `cd` lines and the project-structure block in README, the compare links at the foot of CHANGELOG, and pull-request links inside released CHANGELOG sections |
| `gmail-read-later-app` | 3 | The `name` field in `package.json` and its two copies in `package-lock.json` |

Released CHANGELOG sections are never edited, so their pull-request links stay
on GitHub's redirect. Only the compare-link block at the foot of the file
changes.

The diagram changes by regeneration, not by hand: the title string in
`docs/build_architecture_diagram.py` means `docs/architecture.drawio` and
`docs/architecture.png` must be rebuilt.

**Tier 2 — identities outside the repository, all under our control.**

- **The GitHub repository.** Renaming is one setting. GitHub redirects the old
  web and git URLs, so nothing breaks at once, but it also releases
  `GmailReadLaterApp` for anyone else to claim, which would kill the redirect.
  So update the local remote (`git remote set-url`) and the CHANGELOG compare
  links in the same pass rather than leaving them on the redirect.
- **The working folder.** Anything keyed by the folder's path moves with it: a
  virtualenv or `node_modules` kept outside the folder, an editor workspace
  file, and any per-project state a coding assistant keeps. Repoint or rename
  each one when the folder moves.

**Tier 3 — Google Cloud. Renaming in place is impossible; migrating is not.**

Nothing in Google Cloud can be renamed. The project ID `gmailreadlaterapp` is
fixed at creation (only the display name is editable), and bucket names are
likewise fixed. So the only route to a clean `gmailreadlater` project is a
**new project, a full rebuild inside it, a cutover, and deleting the old one.**

That is a migration, not a blocker. Most of it is already written down: the
"One-time setup" section of
[CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md) is this procedure, because
it was written to run against an empty project. Attach billing, enable the
four APIs, create the bucket, create the three secrets, bind the four IAM
roles, `gcloud run deploy`, set `APP_BASE_URL`. Perhaps an hour of commands,
all of them repeatable and recoverable.

Four things sit outside that script and carry the actual cost:

- **The OAuth consent screen must be built and published again**, and this is
  the one step with an external dependency. The app requests `gmail.modify`,
  a restricted scope, and [GMAIL_SETUP.md](GMAIL_SETUP.md) records why the
  screen must reach "In production": left in Testing, Google expires the
  refresh token after seven days and the app demands a weekly re-login. The
  current project cleared that bar some time ago. Whether a *new* project can
  still publish an unverified app on a restricted scope as easily is not
  something the repository can answer: **check it in the console before
  committing to the migration**, because a verification queue would stall the
  whole item. Everything else here is reversible in minutes; this is not.
- **Every existing token dies.** A new project means a new client ID, and
  tokens are per-client. The drill is already step 1.4 of the deployment doc:
  replace `credentials.json`, delete the local `token.json`, sign in once
  locally, copy the fresh token into the new bucket. Fifteen minutes, and the
  failure mode is a re-login rather than data loss.
- **The custom domain has to be cut over.** It is a Cloud Run direct domain
  mapping with auto-managed TLS ([CHANGELOG.md](../CHANGELOG.md)). Moving it
  means deleting the mapping on the old service, creating it against the new
  one, repointing DNS, and waiting for a fresh certificate. The domain is the
  bookmark on the phone and tablet, so this is the only window where the app
  is actually unavailable. The domain **already reads `readlater`**, so the
  public identity needs no rename at all.
- **The login tripwire must be rebuilt**: the alerting policy matching
  `login-event` and its email notification channel, which needs verifying
  again in the new project. Step 6 of
  [CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md) carries the policy as an
  applyable JSON file, so this is two commands. Only the
  `notificationChannels` ID and the project ID inside it change.

Two things carry over unchanged. The Cloud Run service is already
`gmail-read-later`, and the three secrets (`gmail-oauth-client`,
`gmail-flask-secret`, `gmail-allowed-email`) carry no suffix either, so both
keep their names in the new project.

Rollback is reasonable. Keep the old project running and untouched until the
new one has served real traffic for a week; `gcloud projects delete` then soft
deletes for 30 days, so even the final step is reversible.

### Why It Matters

Consistency of naming, nothing more: the product says one thing and the
repository says another, and every new doc has to pick one. Rated High at the
owner's request. Measured against the scale at the top of this file it is
closer to Low, and nothing depends on it.

What that rating has to survive is the gap between the tiers. Tiers 1 and 2
are half a day and carry no risk. Tier 3 is a Google Cloud migration that
touches the live OAuth client, the token store and the custom domain, for no
functional gain: the only thing it buys is that `gcloud config set project`
stops saying `gmailreadlaterapp`.

So the tiers are separable, and the item should be *scoped* before it is
started:

| Scope | Cost | Result |
| --- | --- | --- |
| Tiers 1 and 2 only | ~half a day, no risk | Repo, GitHub and local folders are clean. Deployment docs still say `gmailreadlaterapp`. |
| All three tiers | Above, plus a day of migration and a consent-screen unknown | Nothing anywhere says `App`. |

Doing Tiers 1 and 2 alone is a complete, coherent piece of work, and it leaves
Tier 3 available later without rework. That is the recommended split unless
the deployment documentation reading `gmailreadlaterapp` is itself the thing
that grates.

### Notes For The Work

- One branch, `feature/enh-07-rename`, carrying nothing else. A rename diff is
  reviewed by skimming, so anything hidden in it will not be seen.
- **Do not touch the string "Read Later" on its own.** It is the Gmail label
  name (`READ_LATER_LABEL`), the `/browse/read-later` route, and
  `readLaterLabel` in the JavaScript. Only the three forms in the table above
  are in scope; a broad replace on "Read Later" would break the label lookup
  against the live mailbox.
- **Settle the scope question first** (the table above), and if Tier 3 is in,
  check the consent-screen situation in the console before any other work
  starts. It is the only step that can fail in a way nothing else can unblock.
- Suggested order for Tiers 1 and 2: rename on GitHub, `git remote set-url`,
  then the in-repo text, then regenerate the diagram, and do the local folder
  moves last, since they break tooling paths while in flight.
- Tier 3, if taken, is a separate pass after Tiers 1 and 2 have landed. Build
  the new project alongside the old one and leave the old one serving until
  the new one is verified; move DNS last. Read the log-based metric out of the
  old project's console before deleting it, since no file in this repository
  describes it.
- Verification is the standard gate: `pytest`, `npm test`, `black` on the
  touched `.py` files, and markdownlint on the touched docs. Then one manual
  run to confirm `start_app.sh` and the header still read correctly.

---

<a id="enh-06"></a>

## ENH-06 — Dark mode, with a sun/moon toggle

**Priority:** Medium · **Effort:** ~half a session
**Where:** [static/css/style.css](../static/css/style.css) — `:root {`, [templates/base.html](../templates/base.html) — `<link rel="stylesheet"`, [app.py](../app.py) — `MESSAGE_FRAME_PREAMBLE = (` · **Regression Net:** `tests/js/`, `tests/test_security_hardening.py`
**Source:** owner request during manual verification of the sandboxed-iframe phase, 2026-09-06

### What It Is

The app has no dark mode. `:root` in `static/css/style.css` defines a single
light palette and `body` is hardcoded to `#f5f5f5`; there is no
`prefers-color-scheme` query, no `color-scheme` declaration, and no
`data-theme` attribute anywhere in the CSS, templates or JavaScript.

So this is not "add a toggle": the toggle is the last step. The work is:

1. A dark value for each `:root` custom property, plus the hardcoded `body`
   background.
2. A theme mechanism: `data-theme="dark"` / `"light"` on the root element, with
   `prefers-color-scheme` as the default when the attribute is absent. Define
   the light palette on bare `:root` so nothing depends on a media query alone.
3. Persistence in `localStorage`, applied before first paint so the page does
   not flash light then switch.
4. The control itself: a sun/moon button in the header in
   `templates/base.html`, with an `aria-label` that reflects the current state.
5. JS to drive it, in a nonced `<script>` block. The CSP has no
   `'unsafe-inline'` for `script-src`, so an inline `on*=` handler will not run.

### Why It Matters

It is a reading app, used for newsletters, often in the evening. Everything
else in the interface is already themed through custom properties, so the
palette work is mechanical rather than invasive.

### Notes For The Work

**The email body is already handled and must stay that way.** The iframe
preamble (`MESSAGE_FRAME_PREAMBLE` in `app.py`) pins the message to a white
sheet regardless of how the app is styled, on purpose: emails assume a light
background and auto-darkening their content is a lossy transform. Dark mode
themes the chrome *around* the message. Do not extend theming into the iframe.

Two things to check while in there. The `.loading-overlay` uses
`rgba(0, 0, 0, 0.5)`, which reads differently against a dark ground. And
`docs/MOCKUPS.md` documents the colour scheme; it will need the dark values
alongside the light ones.

A browser-level check is not needed; a jsdom test can assert that the toggle
flips `data-theme` and that the choice survives a reload, which is the whole
behaviour.

---

<a id="enh-09"></a>

## ENH-09 — Show attachments and inline images

**Priority:** Low · **Effort:** ~2 days
**Where:** [gmail_manager.py](../gmail_manager.py) — `def _extract_body_parts(`, [gmail_manager.py](../gmail_manager.py) — `def _img_attribute_allowed(`
**Source:** in-session code review, 2026-12-02

### What It Is

The message page shows only the first HTML part, or the first plain-text part.
Attachments are never listed, so a saved email with a PDF gives no sign that
the PDF exists. Inline images referenced as `cid:` are dropped, because
`_img_attribute_allowed` admits only `http(s)` sources. Two pieces of work:

1. List attachments (name, type, size) under the message, each with a link to
   a route that streams it through `messages.attachments.get`.
2. Rewrite `cid:` image sources to the same route, so inline images render.

### Why It Matters

This is a read-later app, and its users save more than newsletters. Today the
only way to reach an attachment is to open the message in Gmail. The gap is
real but has not been reported in use, hence Low.

### Notes For The Work

A new route that serves email-supplied bytes from the app's own origin is a
security surface: send `Content-Disposition: attachment` and the declared type
with `nosniff` so nothing renders inline in the app's origin, and keep the
iframe's CSP inheritance in mind before letting `cid:` images load from it.
Review the route as security-sensitive code, the way the sanitizer is
reviewed. Attachment-backed text bodies are the same API call and belong in
the same pass as [KI-07](KNOWN_ISSUES.md#ki-07)'s attachment half.
