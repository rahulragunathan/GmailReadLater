# Enhancements

Candidate work, highest priority first. [ROADMAP.md](ROADMAP.md) carries the
one-line index; this file carries enough detail to pick an item up without
digging.

Each entry has a stable ID — use it in branch names (`feature/enh-01-<slug>`)
and in the CHANGELOG entry that closes it. When an item ships, delete it from
here and from the ROADMAP index; the record lives in
[CHANGELOG.md](../CHANGELOG.md). An item dropped rather than built moves to
"Decisions taken and not taken" in [CLAUDE.md](../CLAUDE.md). IDs are never
reused.

## Priority

Priority is about value, not urgency. Effort is a rough estimate — a session,
or days.

| Level | Means |
|-------|-------|
| **High** | Closes a gap hit during real use. |
| **Medium** | Worth doing when the area is already open. Removes a sharp edge or a duplication. |
| **Low** | Tidying. Do it while passing through. |

**Anything security-related is rated at least High**, the same floor
[KNOWN_ISSUES.md](KNOWN_ISSUES.md) applies. A security enhancement is not
optional tidying just because nothing is broken yet.

---

<a id="enh-01"></a>
## ENH-01 — Render newsletter CSS inside a sandboxed iframe

**Priority:** High · **Effort:** ~1 session
**Where:** [gmail_manager.py](../gmail_manager.py) (`sanitize_html`), [templates/message.html](../templates/message.html), [static/js/](../static/js/) · **Regression net:** `tests/test_sanitize_html.py`

### What it is

`sanitize_html()` strips `<style>` blocks, so newsletters that lay out with CSS
classes render as an unstyled left-aligned column. The fix is not to sanitize
the CSS but to move the email into its own document: render the sanitized body
into a sandboxed `srcdoc` iframe, where the browser's document boundary keeps
email CSS away from the app's own chrome.

With that isolation in place, `<style>` blocks and inline styles can pass
through untouched, and only `<script>` and `on*=` handlers still need
stripping.

Four pieces of work:

1. **Server** — allow `<style>`, pass inline CSS through, and stop bleach's
   serializer escaping the CSS text.
2. **Client** — `static/js/message-frame.js` to size the iframe to its content.
3. **Wire-up** — the iframe in `templates/message.html`, its CSS, `frame-src
   'self'` in the CSP, and a route test.
4. **Docs** — README, ARCHITECTURE and its diagram, CLAUDE.md's Security
   section, and CHANGELOG.

### Why it matters

This is the only open item that changes daily reading. Most of what the app is
used for is newsletters, and a good share of them are laid out with CSS
classes in a `<head><style>` block. Today those arrive as a wall of unstyled
text.

### Notes for the work

**Server and client land together or not at all.** Passing `<style>` and
arbitrary inline CSS through without the iframe is a security regression:
email CSS would land in the app's own document and could restyle or overlay
app chrome. There is a stale branch, `feature/sanitize-style-blocks`, that has
only the server half committed. Do not merge or deploy it. Bring its work in
uncommitted and redo the rest:

```bash
git restore --source=feature/sanitize-style-blocks -- gmail_manager.py tests/test_sanitize_html.py docs/superpowers/
```

**The serializer detail that took three attempts to get right.** Allowing
`<style>` alone makes bleach's serializer escape `>` inside the block, so
`a > span` becomes `a &gt; span` and child combinators break. Two rejected
fixes: stashing `<style>` spans with a regex before bleach (a regex then
defines the sanitizer boundary, and the CSS never passes through bleach), and
running `html.unescape()` over bleach's output (a real bypass — entities
already in the source such as `&lt;img onerror=...&gt;` are not re-escaped by
bleach, so unescaping materializes live markup outside `ALLOWED_TAGS`). The
form that works sets `_CLEANER.serializer.escape_rcdata = False` on a
module-level `Cleaner`: html5lib ends rawtext at the first literal `</style>`,
so verbatim emission cannot break out, and pre-existing entities stay escaped.
The attribute exists on bleach 6.4.0's vendored serializer. Keep the
regression tests for both bypass directions.

**Links must still open.** `sandbox="allow-same-origin"` blocks popups and
top-level navigation, so a clicked newsletter link would navigate the iframe
itself, inside the app page. Add `allow-popups allow-popups-to-escape-sandbox`
to the sandbox attribute and put `<base target="_blank" rel="noopener">` in
the injected `srcdoc` preamble. Keep `allow-scripts` out.

Manual checks: a class-laid-out newsletter renders centred; a link opens in a
new tab; `frame-src` is right in devtools.

The iframe also closes two open defects as a side effect:
[KI-03](KNOWN_ISSUES.md#ki-03), where email `class` attributes drive the app's
own CSS, and [KI-06](KNOWN_ISSUES.md#ki-06), where relative image URLs make the
browser call the app. Both stop mattering once the body is in its own document.
Related: [UNK-06](OPEN_QUESTIONS.md#unk-06) on how the isolation gets proved,
[UNK-07](OPEN_QUESTIONS.md#unk-07) on unclosed `<style>` tags.

---

<a id="enh-02"></a>
## ENH-02 — Clear the npm dev-dependency alerts and stop them recurring

**Priority:** High · **Effort:** ~30 minutes
**Where:** [package.json](../package.json), [.dockerignore](../.dockerignore) · **Regression net:** `npm test`

### What it is

GitHub reports 9 open Dependabot alerts. All 9 are npm packages in
`package-lock.json`, and every one is a transitive dev dependency of `vitest`,
the JavaScript test harness. The work is one `vitest` major bump plus an
`npm audit fix`, then two pieces of hygiene so the noise does not come back.

Installed today: `vitest` 2.1.9, `vite` 5.4.21, `esbuild` 0.21.5, `postcss`
8.5.16, `nanoid` 3.3.15.

| # | Sev | Package (installed → fixed) | Advisory | Reachable here? |
|---|---|---|---|---|
| 3 | Critical | vitest 2.1.9 → 3.2.6 | [GHSA-5xrq-8626-4rwp](https://github.com/advisories/GHSA-5xrq-8626-4rwp) — Vitest UI server allows arbitrary file read and execute | No. Needs the UI server listening. `package.json` runs `vitest run` only and `@vitest/ui` is not installed. |
| 4 | High | vite 5.4.21 → 6.4.3 | [GHSA-fx2h-pf6j-xcff](https://github.com/advisories/GHSA-fx2h-pf6j-xcff) — `server.fs.deny` bypass via Windows alternate paths | No. Windows-only, and no Vite dev server is ever started. |
| 8 | High | nanoid 3.3.15 → 3.3.16 | [GHSA-28wg-ghj8-5hjv](https://github.com/advisories/GHSA-28wg-ghj8-5hjv) — non-secure generators loop indefinitely on negative size | No. Needs an attacker-controlled `size` inside build tooling. |
| 10 | High | nanoid 3.3.15 → 3.3.18 | [GHSA-2v37-7h3g-55p8](https://github.com/advisories/GHSA-2v37-7h3g-55p8) — custom generators loop indefinitely when size is zero | No. Same reasoning as #8. |
| 6 | High | postcss 8.5.16 → 8.5.18 | [GHSA-r28c-9q8g-f849](https://github.com/advisories/GHSA-r28c-9q8g-f849) — `sourceMappingURL` path traversal discloses arbitrary `.map` files | No. Nothing feeds untrusted CSS through postcss; there is no CSS build step. |
| 9 | Medium | postcss 8.5.16 → 8.5.23 | [GHSA-fxqj-rqcc-2cmp](https://github.com/advisories/GHSA-fxqj-rqcc-2cmp) — incomplete fix of the above | No. Same reasoning as #6. |
| 5 | Medium | vite 5.4.21 → 6.4.3 | [GHSA-v6wh-96g9-6wx3](https://github.com/advisories/GHSA-v6wh-96g9-6wx3) — `launch-editor` leaks NTLMv2 hashes via UNC paths | No. Windows-only. |
| 2 | Medium | vite 5.4.21 → 6.4.2 | [GHSA-4w7w-66w2-5vf9](https://github.com/advisories/GHSA-4w7w-66w2-5vf9) — path traversal in optimized-deps `.map` handling | No. Dev-server-only; no listening dev server. |
| 1 | Medium | esbuild 0.21.5 → 0.25.0 | [GHSA-67mh-4wv8-2f99](https://github.com/advisories/GHSA-67mh-4wv8-2f99) — any website can query the dev server and read the response | No. Dev-server-only; `vitest run` transforms in-process without listening on a port. |

### Why it matters

There is no live exposure. The Cloud Run image installs `requirements.txt`
with pip and never runs npm, and `npm audit --omit=dev` reports 0. The value is
a clean alert list, so a future alert that *does* matter is visible instead of
buried in nine that do not.

### Notes for the work

1. `standardize-node-envs.sh install . -- --save-dev vitest@latest` — never a
   bare `npm install`, which replaces the `node_modules` symlink with a real
   directory on Drive. The current major pulls `vite` 7 and `esbuild` 0.25+,
   clearing #1–#5.
2. `npm audit fix` for the remaining transitive `nanoid` and `postcss` pins
   (#6, #8, #9, #10). Non-breaking.
3. `npm test` must still pass. Migration risk is low: one test file
   (`tests/js/random-nav.test.js`), one test, using only `describe`/`it`/
   `expect` and a jsdom environment.
4. Confirm `npm audit` reports 0 and the alerts close on GitHub.

Worth doing in the same pass:

- **Add `.github/dependabot.yml`** so npm and pip updates arrive as grouped
  weekly PRs instead of accumulating as raw alerts. Group dev dependencies
  into one PR to keep the noise down.
- **Add `node_modules`, `package.json` and `package-lock.json` to
  `.dockerignore`.** The image never installs npm packages, but `COPY . .`
  currently pulls the manifests and a dangling `node_modules` symlink into it.
  Excluding them keeps the JS tree provably out of production.

---

<a id="enh-03"></a>
## ENH-03 — Bind pending OAuth flows to the session

**Priority:** High · **Effort:** ~2 hours
**Where:** [gmail_auth.py:73](../gmail_auth.py#L73), [gmail_auth.py:188-193](../gmail_auth.py#L188-L193) · **Regression net:** `tests/test_app_routes.py`

### What it is

Pending OAuth flows live in one process-wide dict capped at ten, evicting the
oldest:

```python
    _MAX_PENDING_FLOWS = 10
...
        with self._flows_lock:
            if len(self._flows) >= self._MAX_PENDING_FLOWS:
                oldest = next(iter(self._flows))
                del self._flows[oldest]
            self._flows[state] = flow
```

`/authorize` is in `AUTH_EXEMPT_ENDPOINTS`, as it must be, so anyone who knows
the deployed URL can reach it. Ten requests evict every pending flow, including
the owner's. Key the pending flow to the session instead, so one visitor cannot
displace another's.

### Why it matters

The consequence is narrow: an anonymous visitor can make the owner's sign-in
fail with "OAuth sign-in could not be matched" if they hit `/authorize` ten
times inside the owner's consent window. Nothing is disclosed and no session is
forged. It is a nuisance that would be hard to diagnose from the symptom.

It is also reachable without an attacker on the network: an email carrying ten
`<img src="/authorize">` tags does the same thing from the owner's own browser
— see [KI-06](KNOWN_ISSUES.md#ki-06).

### Notes for the work

The `state` value already ties the callback to the flow. Storing the flow
against the session id, or storing the state in the session and rejecting a
callback whose state is not the session's, removes the shared dict as the
contended resource. The session is already rotated on login
(`session.clear()`), so check the ordering: the pending state must survive the
redirect to Google but must not survive the rotation. Related: the callback
already validates `state` against the session for login-CSRF, so most of the
plumbing exists.

---

<a id="enh-04"></a>
## ENH-04 — Block remote images by default

**Priority:** High · **Effort:** ~2 days
**Where:** [gmail_manager.py](../gmail_manager.py) (`sanitize_html`), [templates/message.html](../templates/message.html)
**Source:** Fable 5.1 sanity-check review, 2026-09-02

### What it is

Newsletters embed tracking pixels. Opening a message in this app fetches them,
which tells the sender the message was read, when, and from roughly where.
Two ways to stop it, in ascending cost:

1. Rewrite `<img src>` to a placeholder and add a "load images" control on the
   message page. Cheap, and it is what mail clients do.
2. Proxy images through the app so the sender sees only the server. More
   faithful rendering, but it makes the app an open fetcher of
   attacker-supplied URLs.

### Why it matters

The leak is real, and it is wider than the pixel: `Referrer-Policy` is
`strict-origin-when-cross-origin`, so an HTTPS tracker also learns the origin of
this private app. The gain is still small for one person reading newsletters
they subscribed to, and option 2 buys an SSRF surface that would need real care
— URL scheme and host allowlisting, redirect limits, response size caps, no
access to link-local or private ranges.

Option 1 is the version worth having if this is ever done. Setting
`Referrer-Policy: no-referrer` is a one-line change worth making either way.

### Notes for the work

`sanitize_html` already allow-lists attributes, so rewriting `src` is a small
change there. The CSP would need `img-src` narrowing to match. Keep the
placeholder's dimensions from the original `width`/`height` so the layout does
not jump when images load. The same `src` filter closes
[KI-06](KNOWN_ISSUES.md#ki-06), so the two are worth doing together.

---

<a id="enh-05"></a>
## ENH-05 — Correct the `get_message_summaries` type hint

**Priority:** Low · **Effort:** ~10 minutes
**Where:** [gmail_manager.py:1236-1250](../gmail_manager.py#L1236-L1250)
**Source:** gemini-3.1-pro-high — repo review, workflow adoption

### What it is

The signature says the argument is a list of ids; the docstring and the body
say it is a list of Gmail message objects:

```python
    def get_message_summaries(self, message_ids: List[str]) -> List[Dict]:
        """
        ...
        Args:
            message_ids: List of message objects containing 'id' and 'threadId'
        """
        ...
        for msg in message_ids:
            message_id = msg["id"]
```

Callers pass the `messages` list straight from `messages.list`, so the
docstring is the accurate one.

### Why it matters

The annotation is actively misleading: it says a caller may pass ids, and a
caller who believes it gets `TypeError: string indices must be integers`. It
is the kind of thing that costs ten minutes to a reader and ten seconds to fix.

### Notes for the work

Either change the hint to `List[Dict]` and rename the parameter to `messages`,
or keep the name and accept ids by mapping upstream in `app.py`. The first is
smaller and matches every existing caller. Nothing else in the file annotates
this shape, so there is no consistency argument for the second.
