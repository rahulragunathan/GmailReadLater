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

Option 1 is the version worth having if this is ever done. Changing
`Referrer-Policy` to `same-origin` is a one-line change worth making either way:
it tells other sites nothing. Do not use `no-referrer`. Flask-WTF requires a
`Referer` header on every HTTPS POST, so that value would break every button in
the deployed app (a POST with a valid token and no `Referer` returned 400 when
tested on 2026-12-22).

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

<a id="enh-12"></a>

## ENH-12 — A searchable newsletter knowledge base, with an MCP endpoint

**Priority:** High · **Effort:** several weeks
**Where:** [gmail_manager.py](../gmail_manager.py) — `def get_message_summaries(`, [gmail_manager.py](../gmail_manager.py) — `def _extract_body_parts(`, [AGENTS.md](../AGENTS.md) — `### A FastAPI port`
**Source:** owner request, 2026-12-07

### What It Is

Turn the newsletters the owner subscribes to into a curated knowledge base
that they can query and explore. Three parts, each built on the one before:

1. **A persistent store of the mail.** Today the app keeps no copy of any
   message. A sync worker copies the messages under chosen labels into a
   store and keeps it current with Gmail's `history.list` from a saved
   `historyId`, run by Cloud Scheduler or by Gmail push (`watch` + Pub/Sub).
   Each record holds the metadata, the labels and the plain text of the body.
2. **Hybrid search.** Full-text keyword ranking (BM25 or similar) and
   semantic search over embedded chunks, merged into one ranking, for example
   by reciprocal rank fusion. Keyword search finds names and exact terms;
   semantic search finds the same idea in other words. Filters by label,
   sender and date. A search box in the app is its first user.
3. **An MCP server endpoint.** A remote MCP server (Streamable HTTP) with
   tools such as `search`, `get_message` and `list_labels`, so an MCP client
   such as Claude can answer questions across the newsletters and link back to
   the messages.

Each part can ship as its own phase.

### Why It Matters

The app is a good place to read one newsletter. It cannot answer "what have
my newsletters said about X this year?" Gmail's own search matches keywords
and returns whole messages, not passages. The newsletters are chosen sources,
so their archive is worth querying.

The High rating comes from the security floor, not from urgency: the MCP
endpoint is a new way to read the mailbox, with its own authentication. As a
feature it is long-term work.

### Notes For The Work

- **This revives the deferred sync layer.** It was set aside in 2026-07
  because speed was its only driver. Search is a new driver: a corpus is a
  prerequisite, not an optimisation. The FastAPI port stays deferred; see
  "Decisions taken and not taken" in AGENTS.md.
- **The store is the first decision.** Firestore has vector search but no
  full-text ranking, so hybrid search would need a second index beside it.
  Engines that do both in one place: Postgres with `pgvector` and `tsvector`
  (Cloud SQL bills while idle), SQLite with FTS5 and `sqlite-vec`, or LanceDB,
  whose data can live in GCS. Cloud Run scales to zero and has no persistent
  disk, so an embedded engine needs a single writer (the sync worker) and
  readers that load a snapshot. Compare cost at one user's scale first. File
  it as an open question when the work starts.
- **Embeddings** come from a hosted model (a call per chunk at sync time and
  one per query) or a small local model in the worker. Store the model name
  with each vector, so a model change can trigger a re-embed.
- **Text extraction** reuses the body parsing in `gmail_manager.py`. Fix
  [KI-05](KNOWN_ISSUES.md#ki-05) and [KI-07](KNOWN_ISSUES.md#ki-07) first, or
  the corpus inherits their garbled and blank bodies.
- **Scope the corpus by label**, not the whole mailbox. It is smaller and
  cheaper, and it keeps personal mail away from a model.
- **Run the MCP server as its own Cloud Run service** that reads the same
  store. The MCP Python SDK serves over ASGI and the app is WSGI Flask; a
  separate service needs no bridge and leaves the app's auth gate unchanged.
- **Authentication for the MCP endpoint.** The auth gate's cookie session does
  not suit an MCP client; the MCP authorization spec uses OAuth 2.1. The
  server must admit only the owner, fail closed the way `Config` does, and
  raise an alert on each new client grant, like the `login-event` alert.
  Review it as security-sensitive code.
- **Prompt injection.** Newsletter text is written by third parties and
  reaches the model as is. Start read-only: no tool that trashes, labels or
  marks mail, because a write tool lets an email instruct the agent to act on
  the mailbox.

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
