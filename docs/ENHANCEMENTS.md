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

The `state` value already ties the callback to the flow, and the callback
checks it against the session. What remains is the eviction policy. Keying
the same capped map by session would still let new sessions push out the
owner's flow, so the fix needs an admission policy that keeps an admitted flow
until it is used or expires, for example refusing new flows at capacity or
expiring entries by age. The session is already rotated on login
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

---

<a id="enh-10"></a>

## ENH-10 — Tighten the GitHub repository settings

**Priority:** Low · **Effort:** ~5 minutes
**Where:** [AGENTS.md](../AGENTS.md) — `does not auto-delete branches` · **Regression Net:** none; settings only
**Source:** handoff from a cloud session, 2026-12-04

### What It Is

One setting is left: turn on automatic head-branch deletion, so GitHub
deletes a pull request's branch when it merges. Then update the sentence in
`AGENTS.md` that says the repository does not auto-delete branches. Making the
CI check required belongs to [ENH-08](#enh-08).

### Why It Matters

It removes a manual step from every release. Low: deleting the branch by hand
works, and a merged branch left behind does no harm.

### Notes For The Work

- No code changes beyond the `AGENTS.md` sentence.
- A deleted branch can be restored from its pull request page.

---

<a id="enh-11"></a>

## ENH-11 — Revisit the code behind the dismissed CodeQL alerts

**Priority:** Low · **Effort:** ~half a day
**Where:** [tests/test_deploy_script.py](../tests/test_deploy_script.py) — `def positional_of(argv)`, [gmail_manager.py](../gmail_manager.py) — `r"<script[^>]*>.*?</script>"`, [token_store.py](../token_store.py) — `class LocalFileTokenStore`
**Source:** CodeQL default setup, first scan, 2026-12-06

### What It Is

The first CodeQL scan after the repository went public raised nine alerts.
All nine were dismissed on 2026-12-06 because none is an exploitable defect,
but each points at code that could be written so the question does not come
up:

- **Six in test code.** Five "incomplete URL substring sanitization" alerts
  are `in` checks on URLs in assertions (`tests/test_deploy_script.py`,
  `tests/test_cloud_run_config.py`), and one "clear-text logging" alert is the
  fake `gcloud` echoing its arguments. Ask whether each test needs a URL
  substring at all, or could compare parsed values or whole strings, and
  whether the deploy-script tests need a fake as large as `tests/fake_gcloud`.
- **The `<script>` pre-pass in `sanitize_html`.** A regex removes `<script>`
  blocks before bleach so their text does not survive as visible text. bleach
  removes the tag itself and the email iframe runs no scripts, so the regex
  is cosmetic. An html5lib-based pass, or a bleach filter that drops the
  element with its children, would remove the pattern CodeQL flags.
- **Logging the credentials file path.** `get_authorization_url()` logs the
  path when the file is missing. It is a path, not a secret; logging only the
  file name, or nothing, ends the alert.
- **The local token file.** `LocalFileTokenStore` stores `token.json` in
  clear text by design. [KI-18](KNOWN_ISSUES.md#ki-18) tracks its
  permissions; the keychain is the alternative for local use.

### Why It Matters

A dismissed alert does not come back for the same code, but a new alert of
the same kind would sit beside these and be easier to wave through. Code that
does not raise the alert keeps the CodeQL list meaningful. Low: none of the
nine is exploitable.

### Notes For The Work

- Reopen an alert in GitHub's Security tab if its code changes in a way that
  makes it matter.
- Change the sanitizer only with the full sanitizer suite green, as AGENTS.md
  requires for that path.
