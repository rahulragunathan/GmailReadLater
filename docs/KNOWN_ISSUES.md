# Known Issues

Open defects, most severe first. [ROADMAP.md](ROADMAP.md) carries the one-line
index; this file carries enough detail to pick an item up without digging.

Each entry has a stable ID — use it in branch names (`bugfix/ki-02-<slug>`)
and in the CHANGELOG entry that closes it. When fixed, delete it from here and
from the ROADMAP index; the record lives in [CHANGELOG.md](../CHANGELOG.md).
IDs are never reused.

Every entry below came from the first external review of this repository
(2026-09-04). None has been fixed yet.

## Severity

| Level | Means |
|-------|-------|
| **Critical** | Loses or corrupts data, or sends wrong information to real recipients. |
| **High** | Silently produces a wrong result, or reports success without doing the work. |
| **Medium** | Wrong under conditions the operator can notice or work around. |
| **Low** | Cosmetic, or wrong in a field nothing consumes. |

**Anything security-related is rated at least High**, whatever its blast radius
looks like in isolation. Security defects compound: a disclosure that reads as
cosmetic becomes the first step of a chain, and the cost of being wrong about
one is not symmetric with the cost of fixing it. This floor overrides the
descriptions above.

---

<a id="ki-01"></a>
## KI-01 — Single-message actions report success when Gmail rejected them

**Severity:** High
**Where:** [app.py:655-701](../app.py#L655-L701), [gmail_manager.py:1011-1032](../gmail_manager.py#L1011-L1032)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

`_modify_message()` catches every exception and reports the outcome as a
boolean:

```python
    def _modify_message(self, message_id, operation_name, api_call) -> bool:
        try:
            api_call()
            self._invalidate_caches(message_id)
            return True
        except Exception as e:
            self.logger.error(f"Error {operation_name}: {e}")
            return False
```

All five single-message routes discard that boolean:

```python
@app.route("/api/mark-read/<message_id>", methods=["POST"])
@api_handler
def mark_read(message_id):
    gmail_manager.mark_as_read(message_id)
    return api_success()
```

The same shape is in `mark_unread`, `add_read_later`, `remove_read_later` and
`delete_message`. `add_label()` and `remove_label()` also return `False`
without raising when the label name cannot be resolved to an id.

The `@retry_with_backoff()` decorator on those manager methods cannot help
either: `_modify_message` catches the exception before the decorator can see
it, so a one-off 429, 503 or timeout fails immediately instead of retrying.

### Example scenario

You open a newsletter and click Delete. Gmail returns a 503. The manager logs
the error and returns `False`; the route answers `{"success": true}`; the
client removes the card and navigates back to the folder. The message is still
there on the next load, and nothing said the delete failed.

### Notes for a fix

Two changes that belong in the same pass:

1. Let `_modify_message` re-raise, so `@retry_with_backoff` sees transient
   failures and `@api_handler` maps a final failure to a 502. That restores the
   retry contract [CLAUDE.md](../CLAUDE.md) describes.
2. Have the routes surface the failure, either through that exception or by
   reading the boolean and answering `api_error(...)`.

Bulk operations already report per-message outcomes, so only the
single-message paths need work. Route tests inject `FakeGmailManager`
(`tests/conftest.py`); a failing variant of it is the natural regression net,
and all five endpoints need a failure-path test. Same root cause as
[KI-02](#ki-02) and [KI-04](#ki-04) — fixing all three together is one
coherent change.

---

<a id="ki-02"></a>
## KI-02 — A failure to list messages renders as an empty folder

**Severity:** High
**Where:** [gmail_manager.py:695-783](../gmail_manager.py#L695-L783)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

`get_label_messages()` converts every failure into an empty result:

```python
        except Exception as e:
            self.logger.error(f"Error fetching messages: {e}")
            return []
```

Expired authorization, a 403, a timeout, a malformed response — all become
`[]`. The hierarchy page then renders "No folders or emails at this level",
which is exactly what a genuinely empty label looks like. As in
[KI-01](#ki-01), the `@retry_with_backoff()` decorator on the method never
sees the exception, so nothing is retried.

### Example scenario

The refresh token has been revoked. You open Media Archive/Tech. Instead of
being sent to `/authorize`, you see an empty folder and conclude your mail is
gone. The only evidence is a line in the Cloud Run log.

### Example scenario, second form

Gmail returns a transient 500 halfway through the `nextPageToken` walk of a
3,000-message label. The messages already collected are discarded and the
folder shows as empty, rather than showing the partial result or retrying.

### Notes for a fix

Return `[]` only for a confirmed missing label — `get_label_id()` already
answers that question separately. Let API failures propagate so
`@retry_with_backoff` retries them and `page_handler` can render a real error.
If a partial result is worth keeping, return what was collected plus an
explicit "incomplete" flag rather than silently truncating.

---

<a id="ki-03"></a>
## KI-03 — Email `class` and `id` attributes drive the app's own CSS

**Severity:** High
**Where:** [gmail_manager.py:180-190](../gmail_manager.py#L180-L190), [static/css/style.css:842-857](../static/css/style.css#L842-L857)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

The sanitizer allows `class` and `id` on every element:

```python
ALLOWED_ATTRIBUTES = {
    "*": ["class", "id", "style", "title", "dir", "lang"],
    ...
}
```

The sanitized body is rendered into the app's own document, so those class
names select the app's own stylesheet. `.loading-overlay.active` is a
full-screen, fixed, `z-index: 9999` panel:

```css
.loading-overlay {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: rgba(0, 0, 0, 0.5);
    display: none;
    z-index: 9999;
}

.loading-overlay.active {
    display: flex;
}
```

Verified against the running sanitizer — the payload passes through untouched:

```
>>> sanitize_html('<div class="loading-overlay active"><h1>Session expired. Sign in again.</h1></div>')
'<div class="loading-overlay active"><h1>Session expired. Sign in again.</h1></div>'
```

No JavaScript is involved, so the CSP nonce does not help. `id` survives too,
so an email can also plant an element that `document.getElementById` finds
before the real one.

### Example scenario

Someone sends a newsletter containing a `loading-overlay active` div holding a
convincing "Your session expired — sign in again" panel with a link to their
own site. Opening the message covers the whole app with it. The URL bar still
shows your own domain, which is the part that makes it work.

### Notes for a fix

The clean fix is [ENH-01](ENHANCEMENTS.md#enh-01): render the body in a
sandboxed iframe, where email markup cannot reach the app's stylesheet or its
DOM at all. That closes this and [KI-06](#ki-06) together.

Until then, dropping `class` and `id` from `ALLOWED_ATTRIBUTES["*"]` is a
one-line mitigation. It costs some newsletter styling — senders that style by
class already lose it, because `<style>` blocks are stripped — so the loss is
mostly inline-styled markup that references classes it no longer has. Prefixing
or namespacing app CSS instead is more work for the same result.

Add a regression test asserting that a body carrying an app class name comes
back without it, or is confined to the iframe.

---

<a id="ki-05"></a>
## KI-05 — Plain-text message bodies are parsed as HTML

**Severity:** High
**Where:** [gmail_manager.py:959-1002](../gmail_manager.py#L959-L1002), [gmail_manager.py:880](../gmail_manager.py#L880)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

Plain text is interpolated into markup without escaping:

```python
        if html_body:
            return html_body
        elif plain_body:
            return f"<pre>{plain_body}</pre>"
```

`_get_message_body()` does the same for single-part `text/plain` messages. The
result goes through `sanitize_html(body)` at line 880, which parses the whole
thing as HTML. So characters that were literal text in the email become markup.

### Example scenario

A plain-text email contains the line:

```
Reply to <alice@example.com> if a < b and see <img src="https://tracker.example/pixel.gif">
```

Rendered, `<alice@example.com>` disappears as an unknown tag, `a < b` mangles
the text that follows it, and the tracking pixel becomes a live image that
fires on open — from a message that contained no HTML at all.

### Notes for a fix

Escape before wrapping:

```python
        elif plain_body:
            return f"<pre>{html.escape(plain_body)}</pre>"
```

and the same in `_get_message_body()`'s single-part branch. `sanitize_html`
runs afterwards and will not double-escape the already-escaped entities, but
verify that with a test — `tests/test_sanitize_html.py` is the right home. A
plain-text message containing `<`, `>`, `&` and a fake `<img>` tag is the
regression case. Related: [KI-06](#ki-06) and
[ENH-04](ENHANCEMENTS.md#enh-04) both concern images that fire on open.

---

<a id="ki-06"></a>
## KI-06 — Relative image URLs in email make the browser call the app

**Severity:** High
**Where:** [gmail_manager.py:201-229](../gmail_manager.py#L201-L229)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

The sanitizer keeps `img` `src` values without checking their shape. Verified:

```
>>> sanitize_html('<img src="/authorize"><img src="/hierarchy/Media%20Archive">')
'<img src="/authorize"><img src="/hierarchy/Media%20Archive">'
```

Rendered in the app's own document, those resolve to the app's origin and are
fetched with the session cookie attached. `javascript:` URLs are correctly
rejected — bleach drops the attribute — so this is about same-origin
navigation, not script execution.

### Example scenario

An email contains twenty `<img src="/authorize">` tags. Opening it fires
twenty authenticated GETs to `/authorize`, each one creating a pending OAuth
flow. The pending-flow map holds ten and evicts the oldest
([ENH-03](ENHANCEMENTS.md#enh-03)), so the owner's own sign-in, if one is in
flight, is evicted and fails. Images pointing at `/hierarchy/<label>` instead
trigger a burst of expensive Gmail-backed page renders.

### Notes for a fix

[ENH-01](ENHANCEMENTS.md#enh-01) closes this: inside a sandboxed iframe
without `allow-same-origin`, a relative URL no longer resolves to the app's
origin with the app's cookies.

Standalone, pass a callable to bleach's `attributes` for `img` `src` and
reject anything that is not an absolute `http(s)` URL to another host. Note
that blocking relative URLs is also what
[ENH-04](ENHANCEMENTS.md#enh-04) would do as a side effect. The app already
404s junk `/message/<id>` requests from relative email URLs, which is the same
problem seen from the other end.

---

<a id="ki-12"></a>
## KI-12 — "Sign Out All Devices" can silently revert

**Severity:** High
**Where:** [app.py:147-173](../app.py#L147-L173)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

Two ways the persisted session epoch loses its value, both ending with revoked
sessions becoming valid again.

**The cache is raised before the write.**

```python
def bump_session_epoch():
    global _session_epoch
    with _epoch_lock:
        base = _session_epoch if _session_epoch is not None else _load_epoch()
        _session_epoch = base + 1
        _epoch_store.save(str(_session_epoch))
    return _session_epoch
```

If `save()` raises, the running instance keeps the higher epoch and does
invalidate its sessions, but the stored epoch is unchanged. The next cold start
loads the old value.

**Missing or malformed state fails open.**

```python
def _load_epoch():
    """Read the epoch from the store, defaulting to 0 when absent/malformed."""
    raw = _epoch_store.load()
    try:
        return int(raw) if raw else 0
    except (TypeError, ValueError):
        return 0
```

Deleting or corrupting the epoch object resets it to 0, and cookies stamped
with epoch 0 — every session issued before the first sign-out-everywhere —
become valid again.

### Example scenario

You believe a device is compromised and press Sign Out All Devices. The GCS
write fails; the page shows a 500 but you are signed out, which reads as
success. Cloud Run scales to zero overnight, the next request cold-starts with
the old epoch, and the attacker's cookie works again.

### Notes for a fix

Persist first, publish second, so a failed write leaves both stores consistent
and the caller's 500 is the truth:

```python
        new_epoch = base + 1
        _epoch_store.save(str(new_epoch))
        _session_epoch = new_epoch
```

For the fail-open half, distinguish "never initialized" from "unreadable".
Writing the epoch once at first startup means a later absence is an error, not
a default, and should refuse to serve rather than resetting to 0. A random
persisted generation instead of a counter removes the guessability too, though
the epoch is not attacker-supplied, so that is defence in depth rather than a
fix.

`tests/` covers the epoch gate; extend it with a store whose `save` raises and
one whose `load` returns junk.

---

<a id="ki-13"></a>
## KI-13 — Re-authorization races the credential refresh

**Severity:** High
**Where:** [gmail_auth.py:124-150](../gmail_auth.py#L124-L150), [gmail_auth.py:200-255](../gmail_auth.py#L200-L255), [gmail_auth.py:266-284](../gmail_auth.py#L266-L284)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

`_wrap_credentials_refresh` serializes refreshes under `_refresh_lock`, and
those refreshes write the new token back to the store. But
`handle_oauth_callback` assigns `self.creds` and saves without taking that
lock, and `_save_credentials` reads mutable `self.creds` rather than an
explicitly passed object. Two unsynchronized writers to the same token.

### Example scenario

You sign in again while a request is in flight on another thread. That request
refreshes the old credentials and, holding the refresh lock, writes them to the
token store — after the callback has already stored the newly authorized
token. The store now holds the old refresh token. Worse, it can interleave the
other way: the callback replaces `self.creds` while a refresh save is midway
through reading it, and the file gets a mix.

Under `min-instances=0` with one worker and eight threads this needs a
coincidence, but re-authorization is exactly when other requests are in flight,
because it usually follows a failure.

### Notes for a fix

Take `_refresh_lock` around every credential replacement and every persist, not
just the refresh path, and make `_save_credentials(creds)` take the object to
save rather than reading `self.creds`. Then the only question is which write
wins, and the lock answers it.

Note that [UNK-04](OPEN_QUESTIONS.md#unk-04) records that the existing
serialization test does not actually exercise concurrency, so this area has
less coverage than it looks. Write the concurrency test first.

---

<a id="ki-14"></a>
## KI-14 — The OAuth account check has no network timeout

**Severity:** High
**Where:** [gmail_auth.py:286-290](../gmail_auth.py#L286-L290)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

```python
    def _account_email_for(self, creds) -> str:
        """Look up the email address of the account behind credentials."""
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        return profile.get("emailAddress", "")
```

`authenticate()` goes to some trouble to give every request a fresh
`AuthorizedHttp` carrying a socket timeout, precisely so a blackholed
connection cannot pin a worker thread. This call bypasses all of it: no
`http=`, no `requestBuilder`, so the client library's default transport with no
timeout.

It runs inside the OAuth callback, on the path that decides whether to save a
token.

### Example scenario

A network path to Google stalls without resetting. The `getProfile` call hangs.
The gunicorn worker has eight threads; a few stuck sign-in attempts take a
meaningful share of them, and there is only one instance.

### Notes for a fix

Reuse the transport factory `authenticate()` already builds. It is a closure
over `creds` and `timeout` today; lifting it to a small method that returns a
timeout-configured `AuthorizedHttp` for a given credential lets both call sites
use it, and removes the duplication at the same time.

---

<a id="ki-15"></a>
## KI-15 — The auth gate can be enabled while session cookies stay non-Secure

**Severity:** High
**Where:** [config.py:70](../config.py#L70), [app.py:105-110](../app.py#L105-L110)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

`Config` refuses to start when `ALLOWED_USER_EMAIL` is set without an explicit
`FLASK_SECRET_KEY`, because the gate must not run on a known signing key. It
applies no such check to `SECURE_COOKIES`, which defaults to `False`:

```python
    SECURE_COOKIES = os.getenv("SECURE_COOKIES", "False").lower() == "true"
```
```python
app.config["SESSION_COOKIE_SECURE"] = Config.SECURE_COOKIES
```

So a deployment that sets the gate but forgets `SECURE_COOKIES=true` runs
publicly with a session cookie the browser will send over plain HTTP.

### Example scenario

A redeploy rebuilds the env vars from a shorter command line and drops
`SECURE_COOKIES`. Everything still works — Cloud Run serves HTTPS, the gate
still gates — so nothing looks wrong. The owner's session cookie, the one that
grants full mailbox access, is now eligible for transmission in clear text on
any downgraded request.

### Notes for a fix

Make the invariant explicit where the others already live, in `Config`: require
`SECURE_COOKIES` whenever `ALLOWED_USER_EMAIL` is set or `APP_BASE_URL` is
`https://`, and raise the same way the secret-key check does. Keep an explicit
opt-out for the case of testing the gate locally over HTTP, so the check is
enforceable rather than something to work around by unsetting the gate.

---

<a id="ki-18"></a>
## KI-18 — The local token file is written non-atomically and world-readable

**Severity:** High
**Where:** [token_store.py:31-34](../token_store.py#L31-L34)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

```python
    def save(self, data: str):
        """Persist the token JSON."""
        with open(self.path, "w") as fh:
            fh.write(data)
```

Two problems in one line. `open(..., "w")` truncates the only copy of the token
before writing, so a crash or a full disk between truncate and write leaves an
empty or half-written `token.json` and no way back except a full re-auth. And
the file is created at `0666 & ~umask`, which is `0644` under the usual `022` —
verified as `0644` in this checkout. `token.json` holds a refresh token
granting full `gmail.modify` access.

This is the local development path. Deployed, `GcsTokenStore` is used instead
and bucket IAM governs access.

### Example scenario

On a shared machine, another local account reads
`GmailReadLaterApp/token.json` and uses the refresh token to read the mailbox
from anywhere, with no sign-in — so no `login-event` line, and no email alert.
The tripwire only sees sign-ins through the app.

### Notes for a fix

Write to a temporary file in the same directory with mode `0600`, flush and
`fsync`, then `os.replace()` onto the destination. That fixes atomicity and
permissions together:

```python
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
```

`os.open`'s mode is masked by the umask like any other create, so add an
explicit `os.chmod(self.path, 0o600)` — which also tightens an existing
`token.json` that was created the old way.

---

<a id="ki-21"></a>
## KI-21 — A missing credentials file returns HTTP 200 and discloses its path

**Severity:** High
**Where:** [app.py:295-310](../app.py#L295-L310)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

```python
    except FileNotFoundError as e:
        logger.error(f"OAuth credentials file not found: {e}")
        return render_template("error.html", error=str(e))
```

Two things go wrong. `str(e)` on a `FileNotFoundError` includes the path, so
the rendered page names `/secrets/credentials.json` — and `/authorize` is in
`AUTH_EXEMPT_ENDPOINTS`, so any anonymous caller can read it. And no status
code is returned, so Flask sends 200: monitoring records a successful request
for a service that cannot authenticate anyone.

### Example scenario

A Secret Manager mount fails on a new revision. The service is completely
broken, but Cloud Run's error-rate graph stays flat because every `/authorize`
hit is a 200. The first sign is that sign-in does not work.

### Notes for a fix

Log the detail, render the generic error page, and return 503 — the service
really is unavailable rather than the request being wrong. The rest of the app
already follows this pattern; `@page_handler`'s generic message is the model.
The route is deliberately outside the decorator because it must work before
Gmail is initialized, so the fix is local to the `except` block.

<a id="ki-04"></a>
## KI-04 — A failed status lookup is reported as "read, not saved"

**Severity:** Medium
**Where:** [gmail_manager.py:1201-1234](../gmail_manager.py#L1201-L1234), [app.py:676-684](../app.py#L676-L684)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

`_get_message_labels()` returns an empty list on any failure:

```python
        except Exception as e:
            self.logger.error(f"Error fetching message labels: {e}")
            return []
```

Both callers read absence as a definite answer:

```python
    def check_message_read_status(self, message_id):
        label_ids = self._get_message_labels(message_id)
        return "UNREAD" in label_ids          # -> False: "already read"

    def check_message_has_label(self, message_id, label_name):
        ...
        return label_id in label_ids          # -> False: "not in Read Later"
```

`GET /api/message/<id>/status` therefore answers
`{"is_read": true, "has_read_later": false}` on a network failure, which is
indistinguishable from the real state. The route also calls
`_get_message_labels` twice — once per field — so the two answers can come
from different snapshots even when both succeed.

### Example scenario

You open a message you had saved to Read Later. The status call hits a
transient Gmail error. The page offers "Add to Read Later" instead of
"Remove", so clicking it re-adds a label the message already has, and the
read/unread toggle points the wrong way.

### Notes for a fix

Fetch the labels once and derive both fields from that response, and let
failures propagate so `@api_handler` returns 502. Then check what
`templates/message.html` does when the status call fails — it should leave the
buttons in their server-rendered state rather than defaulting them. Same root
cause as [KI-01](#ki-01) and [KI-02](#ki-02).

---

<a id="ki-07"></a>
## KI-07 — Legacy-encoded and attachment-backed bodies render blank

**Severity:** Medium
**Where:** [gmail_manager.py:897-957](../gmail_manager.py#L897-L957)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

`_decode_body_data()` assumes UTF-8 and assumes correct base64 padding:

```python
        try:
            return base64.urlsafe_b64decode(data).decode("utf-8")
        except Exception as e:
            self.logger.warning(f"Error decoding {content_type} body: {e}")
            return None
```

Verified on this repo's Python 3.13:

- `"café".encode("windows-1252")` round-tripped through base64 raises
  `UnicodeDecodeError` on `.decode("utf-8")`.
- Unpadded base64 raises `binascii.Error: Incorrect padding`.

`_extract_body_parts()` never reads the part's `charset`, so nothing upstream
corrects for it, and it ignores parts whose content arrives through
`body.attachmentId` rather than `body.data`. Every failure returns `None`, and
the HTML part and the plain-text part of one message usually share a charset,
so the fallback fails the same way.

### Example scenario

A newsletter sent as `Content-Type: text/html; charset=windows-1252` — common
from older mailing-list software — opens with an empty body. Subject, sender
and date render normally, which makes it look like an empty email rather than
a decoding failure. A warning goes to the log; nothing reaches the page.

### Notes for a fix

Read the charset from the part's `Content-Type` header (it is in
`part["headers"]`), pass it into `_decode_body_data`, and fall back to UTF-8
and then to `errors="replace"` so a mis-declared charset degrades to mojibake
rather than a blank page. Pad defensively before decoding:
`data += "=" * (-len(data) % 4)`. The padding half is theoretical — Gmail
returns padded base64 today — but it is one line.

Attachment-backed text parts need a `messages.attachments.get` call, which is
a larger change; decide whether they are worth supporting or whether an
explicit "body could not be loaded" message is enough. Either way the current
silent blank is the thing to remove. Tests fake Gmail at the HTTP boundary, so
a canned windows-1252 message is a direct regression test.

---

<a id="ki-08"></a>
## KI-08 — The label list never expires

**Severity:** Medium
**Where:** [gmail_manager.py:670-692](../gmail_manager.py#L670-L692)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

```python
    def get_labels(self, use_cache: bool = True) -> List[Dict]:
        if use_cache and self._labels_cache is not None:
            return self._labels_cache
        ...
        self._labels_cache = labels
        self._label_map_cache = {label["id"]: label["name"] for label in labels}
```

`_labels_cache` is assigned in `__init__` and in `get_labels`, and nowhere
else. Nothing clears it, and it has no TTL, so the label list is frozen at
whatever Gmail returned on the first request of the process. `GMAIL_CACHE_TTL`
does not apply.

The two caches are also published in the wrong order: `_labels_cache` is set
first, so another thread can see labels as cached, skip the rebuild, and get
`{}` from `get_label_map()`. Summaries built in that window cache raw label
ids where names belong.

### Example scenario

You add `Media Archive/Tech/AI` in Gmail and refresh the app. The folder does
not appear. It will not appear until Cloud Run cold-starts, which on
`min-instances=0` might be the next morning, or never during a busy day. The
same applies to renames and deletions.

### Notes for a fix

Put the label list behind a `CacheStore` like the other three, so
`GMAIL_CACHE_TTL` governs it, or force a refresh when a configured label name
fails to resolve. The docstring and
[ARCHITECTURE.md](ARCHITECTURE.md) said the cache was "cleared on label
changes"; both were corrected to describe the real behavior when this issue
was filed, so the fix must update them again.

For the ordering, build both values locally and publish the map before the
marker the fast path reads:

```python
        label_map = {label["id"]: label["name"] for label in labels}
        self._label_map_cache = label_map
        self._labels_cache = labels      # published last
```

`app.py`'s `init_gmail()` already uses that publish-last idiom for `service`
and `gmail_manager`; match it.

---

<a id="ki-09"></a>
## KI-09 — `GMAIL_MAX_RETRIES` controls almost nothing, and 403 rate limits are not retried

**Severity:** Medium
**Where:** [gmail_manager.py:389-480](../gmail_manager.py#L389-L480), [gmail_manager.py:663-668](../gmail_manager.py#L663-L668)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

Two separate defects in the same retry machinery.

**The configured retry count is inert.** Eleven methods carry a bare
`@retry_with_backoff()`, which binds `max_retries=DEFAULT_MAX_RETRIES` — the
literal `3` — at import time:

```python
def retry_with_backoff(
    max_retries: int = DEFAULT_MAX_RETRIES,
    ...
```

`Config.GMAIL_MAX_RETRIES` (default 5, and set to 5 in `.env.example`) reaches
`GmailManager.__init__` and is stored as `self.max_retries`, but only
`_batched_fetch()` reads it. So the setting governs batch re-batching and
nothing else: not `get_labels`, not message listing or details, not single
mutations, not `batchModify`.

**Gmail's retryable 403s are treated as permanent.** Only 429 and 5xx are
retried. Gmail also returns HTTP 403 with reasons `rateLimitExceeded` and
`userRateLimitExceeded`, which
[Google's error guidance](https://developers.google.com/workspace/gmail/api/guides/handle-errors)
says to handle with exponential backoff. Here they fall straight through to
placeholders, zero counts, or a failed change.

### Example scenario

You set `GMAIL_MAX_RETRIES=5` after seeing transient failures, restart, and
nothing changes: every path except batch re-batching still gives up after
three. Separately, a burst of bulk actions trips Gmail's per-user rate limit,
which answers 403 `userRateLimitExceeded`; the app treats it as a permanent
error and the operation fails outright instead of backing off.

### Notes for a fix

Make retrying instance-aware rather than decoration-time — a helper method
that reads `self.max_retries`, or a decorator that resolves the count from
`self` at call time. Then extend the retryable set to parse the `HttpError`
reason and include the two documented rate-limit reasons, in both
`retry_with_backoff` and `_is_retryable_item`. Honour `Retry-After` when Gmail
sends it, and add jitter so concurrent threads do not retry in lockstep.

Note the second-order effect: `max_retries` is stored on the manager, and
constructing a second `GmailManager` changes the batch retry count seen by
existing ones. Worth checking while in there.

---

<a id="ki-10"></a>
## KI-10 — Offset pagination rescans the label and can skip or duplicate messages

**Severity:** Medium
**Where:** [app.py:471-488](../app.py#L471-L488), [app.py:703-716](../app.py#L703-L716), [gmail_manager.py:740-783](../gmail_manager.py#L740-L783)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What happens

`_load_message_page()` pages with a Python slice over the complete id list:

```python
def _load_message_page(label_path: str, offset: int = 0) -> dict:
    messages = gmail_manager.get_label_messages(label_path, recursive=False)
    chunk = messages[offset : offset + Config.MESSAGES_PER_PAGE]
```

`get_label_messages()` with `max_results=None` walks `nextPageToken` to
exhaustion, 500 ids per call, and nothing caches the result. Two consequences:

- **Cost.** Showing messages 100–200 costs the same as showing 0–100, and both
  pay for the entire label, every time.
- **Correctness.** The numeric offset addresses a list that Gmail may have
  reordered between requests. New mail arriving at the head shifts everything
  down by one, so the next chunk repeats a message; archiving one shifts the
  other way and a message is skipped.

### Example scenario

A folder holds 3,000 messages. Opening it makes 6 `messages.list` round-trips
before a single summary is fetched. Scrolling to the bottom costs roughly 180
`messages.list` calls returning ids that are immediately discarded. Meanwhile a
newsletter arrives; the message that was at index 99 moves to 100 and appears
twice in the list you are reading.

### Notes for a fix

Page with Gmail's own `pageToken` instead of a numeric offset: the fragment
endpoint returns the next page token rather than `next_offset`, and
`static/js/message-management.js` carries it back. That fixes both halves at
once, because a token addresses a position in Gmail's own ordering.

Two things it changes. `total_count` comes from `len(messages)` today and would
have to come from `get_label_counts()`. And the contract of
`/api/hierarchy/<path>/messages` changes, which the infinite-scroll code
depends on and which has no JavaScript test — see
[UNK-03](OPEN_QUESTIONS.md#unk-03).

A caching-only fix (hold the id list in a `CacheStore` per label) removes the
repeat cost but not the skip-and-duplicate behavior, and adds a window where
the cached list is staler than the page claims. It is a smaller change, not a
complete one.

---

<a id="ki-11"></a>
## KI-11 — Select All past 100 messages makes every bulk action fail

**Severity:** Medium
**Where:** [app.py:631-642](../app.py#L631-L642), [static/js/message-management.js:238-353](../static/js/message-management.js#L238-L353)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

The server caps a bulk request at 100 ids:

```python
    if len(message_ids) > 100:
        raise ValidationError(ErrorMessages.MAX_BULK_EXCEEDED)
```

The client has no matching limit. Infinite scroll appends cards without bound,
Select All selects every rendered checkbox, and the whole request is rejected.
Nothing is chunked and nothing partially succeeds — the action fails
completely.

The cap is also well below what Gmail supports: `batchModify` accepts up to
1,000 ids in one call, and the app already uses it.

### Example scenario

You open a 400-message folder, scroll to the bottom to load it all, press
Select All, and press Mark as Read. You get "Maximum 100 messages" and nothing
is marked. The only way through is to select 100 at a time by hand, four
times, which is precisely what Select All exists to avoid.

### Notes for a fix

Chunk on the client — split the selected ids into batches the server accepts,
issue them in sequence, and aggregate the per-message results the bulk
endpoints already return. `applyBulkResultToDom` already handles partial
results, so the aggregation has somewhere to go.

Raising the server cap toward Gmail's own limit is the complementary half, but
do it deliberately: the cap also bounds the work one request can ask for, and
bulk trash still sends one `trash()` per message through the batch endpoint
rather than a single call. Related: [UNK-01](OPEN_QUESTIONS.md#unk-01) asks
what these controls should act on in the first place.

---

<a id="ki-16"></a>
## KI-16 — Label names containing URL delimiters produce broken links

**Severity:** Medium
**Where:** [templates/hierarchy.html:7-12](../templates/hierarchy.html#L7-L12), [templates/hierarchy.html:41-59](../templates/hierarchy.html#L41-L59)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

Label names are concatenated straight into `href`:

```html
        <a href="/hierarchy/{{ crumb.path }}">{{ crumb.name }}</a>
```
```html
        <a href="/hierarchy/{{ child.name }}" class="folder-card">
```

Jinja's autoescaping handles HTML entities, not URL encoding. A label
containing `#` truncates at the fragment, `?` starts a query string, and a
stray `%` can form an invalid escape sequence. Gmail allows all three in label
names.

### Example scenario

A label named `Media Archive/Tech/C# and .NET` renders as
`/hierarchy/Media Archive/Tech/C# and .NET`. The browser sends
`/hierarchy/Media Archive/Tech/C`, the app looks up a label that does not
exist, and the folder appears empty. Nothing indicates that the link was the
problem.

### Notes for a fix

Build both links with `url_for("hierarchy", label_path=...)`, which
percent-encodes the path segment. Check the other direction too: the route is
`<path:label_path>`, so Flask decodes it back, but `%` in a label name is worth
a round-trip test. Add a fixture label containing `#`, `?`, `%` and a space to
the route tests.

---

<a id="ki-17"></a>
## KI-17 — Not-found and bad-request conditions are reported as 500

**Severity:** Medium
**Where:** [app.py:447-468](../app.py#L447-L468), [app.py:602-628](../app.py#L602-L628), [app.py:631-652](../app.py#L631-L652)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

Both handlers end in a catch-all that flattens everything to a server error.

`page_handler` turns a Gmail 404 into a 500 page:

```python
        except Exception as e:
            logger.error(f"Error in {func.__name__}: {e}")
            return render_template("error.html", error="Something went wrong."), 500
```

A hex-shaped message id that was deleted elsewhere passes the route guard,
`messages.get` raises 404, and the reader sees "Something went wrong" instead
of "that message is gone". `exceptions.py` defines `NotFoundError` mapped to
404; nothing raises it here.

`api_handler` does the same to client errors. `request.get_json()` raises
werkzeug's `BadRequest` on malformed JSON or a wrong content type — an
`HTTPException`, not a `GmailAppError` — so it falls to:

```python
        except Exception as e:
            logger.error(f"Unexpected error in {func.__name__}: {e}")
            return api_error("An unexpected error occurred.")
```

which answers 500. A JSON list or integer body reaches `data.get(...)` and
raises `AttributeError` the same way, and an unhashable element in
`message_ids` fails later inside `dict.fromkeys`.

### Example scenario

You open a bookmarked message that you deleted from your phone. The page says
"Something went wrong", suggesting the app is broken rather than the message
being in Trash. Meanwhile the monitoring signal is wrong in both directions:
client mistakes inflate the 500 rate, and a real 500 is harder to spot.

### Notes for a fix

Map Gmail's 404 to `NotFoundError` where the message is fetched, and let
`page_handler` render a 404 page for it. Have `page_handler` also treat
credential failure as a reason to re-authorize rather than a generic error.

For the API side, parse the body with `request.get_json(silent=True)` and raise
`ValidationError` when it is `None` or not a dict, and validate each id as a
hex string in `validate_message_ids` before anything downstream can choke on
it. `api_handler` should let `HTTPException` through rather than swallowing it.

---

<a id="ki-19"></a>
## KI-19 — An in-flight read can repopulate the cache after a write invalidates it

**Severity:** Low
**Where:** [gmail_manager.py:548-565](../gmail_manager.py#L548-L565), [gmail_manager.py:786-818](../gmail_manager.py#L786-L818), [gmail_manager.py:1236-1284](../gmail_manager.py#L1236-L1284)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

Reads fetch and then store; writes invalidate. Nothing orders the two. Thread A
fetches a message's metadata, thread B marks it read and removes its cache
entry, then thread A stores the response it fetched before the change. The
stale state stays cached for the full TTL.

### Example scenario

You mark a message read from the folder view while another tab is loading the
same folder. The other tab's in-flight fetch lands after the invalidation and
re-caches the message as unread. The bold subject comes back on the next
render and stays for up to `GMAIL_CACHE_TTL` — 900 seconds by default.

Rated Low because one user with one instance rarely produces the interleaving,
and the visible effect is a stale unread dot rather than a wrong action.

### Notes for a fix

A per-key generation counter is the standard answer: record the generation when
the read starts, bump it on every invalidation, and store the response only if
the generation is unchanged. `CacheStore` would carry the counter alongside the
value. Do this only if the stale-state reports become real, since the machinery
costs more than the symptom.

---

<a id="ki-20"></a>
## KI-20 — Auto-mark-as-read waits for every remote image

**Severity:** Low
**Where:** [templates/message.html:94-106](../templates/message.html#L94-L106)
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What happens

```javascript
// Load message status and auto-mark on full page load
window.addEventListener('load', async function() {
    await loadMessageStatus();

    if (!messageStatus.is_read) {
        autoMarkAsReadTimeout = setTimeout(async () => {
```

`window.load` fires only after every subresource has finished, including remote
newsletter images. Until then the status has not loaded and the three-second
timer has not started, so the action buttons stay in their initial state. The
navigation setup was already moved to `DOMContentLoaded` for exactly this
reason; the status and auto-mark path was not.

### Example scenario

A newsletter references a tracking pixel on a host that accepts the connection
and never answers. `window.load` does not fire until the browser's own timeout.
The message is never auto-marked read, and the read/unread button sits
unresponsive — contradicting the documented "marked read after 3 seconds".

### Notes for a fix

Move the handler to `DOMContentLoaded`, alongside `initializeNavigation`. The
status call is a network round-trip of its own and does not need the images.
Base the three seconds on when the message rendered rather than on subresource
completion. Related: [ENH-04](ENHANCEMENTS.md#enh-04) would stop loading those
images at all.

---
