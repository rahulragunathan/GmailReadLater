# Known Issues

Open defects, most severe first. [ROADMAP.md](ROADMAP.md) carries the one-line
index; this file carries enough detail to pick an item up without digging.

Each entry has a stable ID. Use it in branch names (`bugfix/ki-02-<slug>`) and
in the CHANGELOG entry that closes it. How an entry enters and closes is in
[ROADMAP.md](ROADMAP.md). IDs are never reused.

Each entry names where it came from on its **Source** line.

Severity and Likelihood are required, and ROADMAP mirrors them. Path and Area
are optional; ROADMAP does not mirror them, and they do not change the order.

**Steps To Reproduce** say how to make the defect happen, from a clean start.
Steps that were run say what was observed; steps read from the code are marked
`predicted, not run`. **Example Scenario** says why it matters, in this app's
own terms.

## Severity

| Level | Means |
| ------- | ------- |
| **Critical** | Loses or corrupts data, or sends wrong information to real recipients. |
| **High** | Silently produces a wrong result, or reports success without doing the work. |
| **Medium** | Wrong under conditions the operator can notice or work around. |
| **Low** | Cosmetic, or wrong in a field nothing consumes. |

**Severity is the consequence if it fires, and nothing about how often.**

**Anything security-related is rated at least High**, whatever its blast radius
looks like in isolation. Security defects compound: a disclosure that reads as
cosmetic becomes the first step of a chain, and the cost of being wrong about
one is not symmetric with the cost of fixing it. This floor overrides the
descriptions above.

## Likelihood

| Level | Means |
| ------- | ------- |
| **Almost Always** | Anyone following the documented workflow hits it. |
| **Likely** | Hit whenever a common condition holds — a second machine, an overlapping run, a particular option. |
| **Rare** | Needs an unusual trigger, or only bites in combination with another failure. |

Judge the harm, not the code path. A defect that is always present but harmful
only in combination with another failure is `Rare`.

## Path

| Level | Means |
| ------- | ------- |
| **Happy Path** | The documented workflow, run normally, with ordinary inputs. |
| **Unusual Input** | Odd but legal data: strange names, exotic formats, a rarely used option. |
| **External Interference** | Another process or user writing the same files, a crash or kill mid-run, a hostile local writer, a filesystem quirk. |

## Area

| Level | Means |
| ------- | ------- |
| **Code** | The defect is in code that runs. |
| **Docs** | The defect is in prose: a skill, a README, a comment. |
| **Tests** | The defect is in a test or its fixture. |

**A grouped entry** holds small findings that share one unit and one kind of
defect. Its title names both, it is rated by its most severe member, and each
member keeps its own bullet. Remove a member when it is fixed; close the entry
when none is left.

---

<a id="ki-35"></a>

## KI-35 — Saved credentials lose their expiry, so every cold start refreshes

**Severity:** High
**Likelihood:** Almost Always
**Path:** Happy Path
**Area:** Code
**Where:** [gmail_auth.py](../gmail_auth.py) — `def _save_credentials(`
**Source:** gpt-6.2-sol:high — phase review pass 1, release 1.2.1

### What Happens

`_save_credentials()` writes the token, refresh token, client and scopes, but
not the access token's expiry. google-auth treats a token without an expiry
as expired, so each cold start refreshes, even right after a fresh sign-in.
`init_gmail()` also loads and refreshes through two separate paths
(`needs_authorization()` then `authenticate()`), which can refresh twice. Each
needless refresh is another chance to hit KI-30.

### Steps To Reproduce

`predicted, not run`

1. Save credentials with a future expiry through an in-memory store, then
   reload them with `_load_credentials()`.
2. The reloaded credentials report expired. They should keep their expiry.

### Example Scenario

Cloud Run scales to zero overnight. The first request each morning refreshes
the token before it can show anything, and if Google is briefly unreachable
the owner is sent to sign in again.

### Notes For A Fix

Save the expiry too (the credentials' own `to_json()` carries it), but keep
the existing fallback that preserves a stored refresh token when a repeat
sign-in returns none: `to_json()` alone would drop it. Load and refresh once
per service initialisation. Test a repeat sign-in with no new refresh token.

---

<a id="ki-23"></a>

## KI-23 — Select All includes messages hidden by the sender filter

**Severity:** High
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [static/js/message-management.js](../static/js/message-management.js) — `function initializeSelectAllButtons(`
**Source:** in-session code review, 2026-12-02

### What Happens

Select All checks every checkbox on the page, including those inside cards the
sender filter has hidden with `.filtered-out`:

```javascript
            selectAllBtn.addEventListener('click', function() {
                const checkboxes = document.querySelectorAll('.message-checkbox');
                checkboxes.forEach(cb => {
                    cb.checked = true;
                    state.selectedMessages.add(cb.dataset.messageId);
                });
```

The bulk action then sends the hidden ids too. Delete moves them to Trash;
Mark as Read and Remove from Read Later change them. The user sees only the
filtered cards and has no sign that others were included, except the count in
the confirm dialog.

### Steps To Reproduce

Run on 2026-12-02 as a jsdom test against the current
`message-management.js`, with `fetch` faked:

1. Render two cards, one from Alice (`a1`) and one from Bob (`b1`).
2. In Filter by Sender, uncheck Bob. Bob's card gets `.filtered-out`.
3. Press Select, then Select All, then Delete, and accept the confirm.
4. Observed: the request body is `{"message_ids": ["a1", "b1"]}`. Expected:
   `["a1"]`.

### Example Scenario

You filter a 100-message Read Later folder to one newsletter, read the visible
issues, and press Select All, then Delete to clear them. The confirm says
"delete 100 email(s)". You expect a dozen, but the number looks like a list
size, so you accept it. Every message in the folder goes to Trash. They can be
recovered for 30 days, but only if you notice.

### Notes For A Fix

Select only visible cards: `.message-card:not(.filtered-out) .message-checkbox`.
Decide what happens to a selection when the filter changes after it was made:
the safe rule is to drop hidden ids from `state.selectedMessages` in
`applyFilter()`. A jsdom test like the reproduction above is the regression
test; `tests/js/` has no coverage of selection today
([UNK-03](OPEN_QUESTIONS.md#unk-03)). Bundle with [KI-11](#ki-11), which is
the same button's other defect.

---

<a id="ki-05"></a>

## KI-05 — Plain-text message bodies are parsed as HTML

**Severity:** High
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `return f"<pre>{plain_body}</pre>"`, [gmail_manager.py](../gmail_manager.py) — `return f"<pre>{decoded}</pre>"`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

Plain text is put into markup without escaping:

```python
        if html_body:
            return html_body
        elif plain_body:
            return f"<pre>{plain_body}</pre>"
```

`_get_message_body()` does the same for single-part `text/plain` messages.
`_parse_message()` then passes the result to `sanitize_html(body)`, which
parses the whole thing as HTML. So characters that were literal text in the
email become markup.

### Steps To Reproduce

Run on 2026-12-02 against the current code:

1. Build a `text/plain` part whose text is
   `Reply to John <john@example.com> or see <https://example.com/x>.`
2. Pass it through `_get_message_body()` and `sanitize_html()`.
3. Observed: `<pre>Reply to John  or see .</pre>`. Both bracketed spans are
   gone. Expected: the text, escaped.

### Example Scenario

A plain-text email contains the line:

```text
Reply to <alice@example.com> if a < b and see <img src="https://tracker.example/pixel.gif">
```

Rendered, `<alice@example.com>` disappears as an unknown tag, `a < b` mangles
the text that follows it, and the tracking pixel becomes a live image that
fires on open, from a message that contained no HTML at all. Quoted replies
(`On Monday, Alice <alice@example.com> wrote:`) lose the address every time.

### Notes For A Fix

Escape before wrapping:

```python
        elif plain_body:
            return f"<pre>{html.escape(plain_body)}</pre>"
```

and the same in `_get_message_body()`'s single-part branch. `sanitize_html`
runs afterwards and will not double-escape the escaped entities, but verify
that with a test. `tests/test_sanitize_html.py` is the right home. A
plain-text message containing `<`, `>`, `&` and a fake `<img>` tag is the
regression case. Related: [KI-06](#ki-06) and
[ENH-04](ENHANCEMENTS.md#enh-04) both concern images that fire on open.

---

<a id="ki-07"></a>

## KI-07 — Legacy-encoded and attachment-backed bodies render blank

**Severity:** High
**Likelihood:** Likely
**Path:** Unusual Input
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `def _decode_body_data(`, [gmail_manager.py](../gmail_manager.py) — `def _extract_body_parts(`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption; re-rated High in-session, 2026-12-02

### What Happens

`_decode_body_data()` assumes UTF-8 and assumes correct base64 padding:

```python
        try:
            return base64.urlsafe_b64decode(data).decode("utf-8")
        except Exception as e:
            self.logger.warning(f"Error decoding {content_type} body: {e}")
            return None
```

`_extract_body_parts()` never reads the part's `charset`, so nothing upstream
corrects for it, and it ignores parts whose content arrives through
`body.attachmentId` rather than `body.data`. Every failure returns `None`. The
HTML part and the plain-text part of one message usually share a charset, so
the fallback fails the same way.

Rated High because the failure is silent: the page renders, the body is empty,
and nothing says why. Three seconds later auto-mark-as-read marks the message
read, so it also drops out of the unread count.

### Steps To Reproduce

Run on 2026-12-02 against the current code:

1. Build a single-part `text/html` payload whose data is
   `<p>Café crème</p>` encoded as ISO-8859-1, then base64url.
2. Pass it through `_get_message_body()`.
3. Observed: `''`, and the log line
   `Error decoding message body: 'utf-8' codec can't decode byte 0xe9`.
   Expected: the paragraph.

Unpadded base64 fails the same way with `binascii.Error: Incorrect padding`
(re-checked on Python 3.14 for the 1.1.8 release).

### Example Scenario

A newsletter sent as `Content-Type: text/html; charset=windows-1252`, common
from older mailing-list software, opens with an empty body. Subject, sender
and date render normally, which makes it look like an empty email rather than
a decoding failure. The message is then marked read.

### Notes For A Fix

Read the charset from the part's `Content-Type` header (it is in
`part["headers"]`), pass it into `_decode_body_data`, and fall back to UTF-8
and then to `errors="replace"`, so a mis-declared charset degrades to mojibake
rather than a blank page. Pad defensively before decoding:
`data += "=" * (-len(data) % 4)`. The padding half is theoretical, since Gmail
returns padded base64 today, but it is one line.

The fix assumes Gmail returns `body.data` in the part's declared charset
rather than transcoding it to UTF-8. Confirm that once against a real
legacy-charset message before writing the test fixture around it.

Attachment-backed text parts need a `messages.attachments.get` call, which is
a larger change; [ENH-09](ENHANCEMENTS.md#enh-09) covers attachments in
general. Either way, remove the silent blank: an explicit "body could not be
loaded" message is the minimum. Tests fake Gmail at the HTTP boundary, so a
canned windows-1252 message is a direct regression test.

---

<a id="ki-06"></a>

## KI-06 — Email URLs can still reach the app's own origin

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `def _img_attribute_allowed(`, [gmail_manager.py](../gmail_manager.py) — `class _PassthroughCSSSanitizer(`
**Source:** gpt-5.6-sol — repo review, workflow adoption; rescoped in the sandboxed-iframe phase

### What Happens

The email body renders in a `srcdoc` iframe. A `srcdoc` document resolves URLs
against the **parent's** base URL and, carrying `allow-same-origin`, holds the
parent's origin. So a URL naming the app is a same-origin request and the
session cookie goes with it. Opening a message is enough to fire it.

`_img_attribute_allowed` requires an `img` `src` to be an absolute `http(s)`
URL, which drops `/authorize` and protocol-relative `//host/path`. Two routes
remain open.

**An absolute URL naming the app's own origin.** The predicate asks only for a
scheme, so `https://readlater.example/authorize` passes.

**Any `url()` in CSS.** `<style>` blocks and inline styles pass through
unparsed by design, which is the point of the iframe, so
`background:url(/authorize)` or an absolute app URL inside a stylesheet is
untouched by the sanitizer.

### Steps To Reproduce

`predicted, not run`

1. Send yourself an HTML email containing
   `<img src="https://<your-app-host>/authorize">` and
   `<div style="background:url(/hierarchy/Media%20Archive)">x</div>`.
2. Open it in the app with the browser's network panel open.
3. Both requests go to the app's origin with the session cookie. Neither
   should leave the frame.

### Example Scenario

An email carries ten `<img>` tags whose `src` is the app's own
`https://<host>/authorize`. Opening it fires ten authenticated GETs, each
creating a pending OAuth flow. The pending-flow map holds ten and evicts the
oldest ([ENH-03](ENHANCEMENTS.md#enh-03)), so an in-flight sign-in is evicted
and fails. A CSS `background:url(/hierarchy/Media%20Archive)` does the same
through a channel the `src` predicate never sees.

### Notes For A Fix

The remaining half needs an **origin-aware** URL policy, not a scheme check:
reject any URL whose host matches the app's own (`APP_BASE_URL`, or
`request.host` when it is unset). That is a small change to
`_img_attribute_allowed`, but it makes the sanitizer depend on configuration,
which it currently does not. Decide whether that coupling is acceptable.

CSS `url()` is the harder half and cannot be fixed without parsing the CSS this
design deliberately does not parse. The realistic options are to accept it, or
to pair it with [ENH-04](ENHANCEMENTS.md#enh-04), which has to walk CSS `url()`
anyway to block remote images. Bundling the two is the sensible route: one CSS
URL policy serving both privacy and same-origin protection.

Removing `allow-same-origin` from the sandbox is **not** an option:
`static/js/message-frame.js` reads `contentDocument` to size the frame, so that
trades a working feature for a partial fix.

---

<a id="ki-12"></a>

## KI-12 — "Sign Out All Devices" can silently revert

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `def bump_session_epoch(`, [app.py](../app.py) — `def _load_epoch(`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What Happens

Three ways revoked sessions become valid again. The third came from the 1.2.1
review (gpt-6.2-sol:high): `get_session_epoch()` caches the epoch for the
life of the process, so a second instance that loaded the old epoch keeps
accepting pre-revocation sessions after another instance saves the new one.
Cloud Run can briefly run two instances during a rollout despite `--max=1`,
and a tagged revision outside the traffic split does not count toward the
cap.

**The cache is raised before the write.**

```python
def bump_session_epoch():
    """Invalidate all sessions by incrementing the persisted epoch + cache."""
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
with epoch 0, which is every session issued before the first
sign-out-everywhere, become valid again.

### Steps To Reproduce

`predicted, not run`

1. Sign in, then press Sign Out All Devices with an epoch store whose `save`
   raises.
2. Restart the app (or let Cloud Run scale to zero).
3. A cookie issued before step 1 is accepted again. It should stay rejected.

### Example Scenario

You believe a device is compromised and press Sign Out All Devices. The GCS
write fails; the page shows a 500 but you are signed out, which reads as
success. Cloud Run scales to zero overnight, the next request cold-starts with
the old epoch, and the attacker's cookie works again.

### Notes For A Fix

Persist first, publish second, so a failed write leaves both stores consistent
and the caller's 500 is the truth:

```python
        new_epoch = base + 1
        _epoch_store.save(str(new_epoch))
        _session_epoch = new_epoch
```

For the fail-open half, distinguish "never initialized" from "unreadable".
Writing the epoch once at first startup means a later absence is an error, not
a default, and the app should refuse to serve rather than reset to 0. A random
persisted generation instead of a counter removes the guessability too, though
the epoch is not attacker-supplied, so that is defence in depth rather than a
fix.

`tests/` covers the epoch gate; extend it with a store whose `save` raises and
one whose `load` returns junk. The third cause needs a two-process case: two
app instances share one healthy store, both load the epoch, one signs out all
devices, and the other must then reject the old session. Re-read the stored
epoch on each check (or on a short interval) rather than caching it for the
life of the process. The comments in `Dockerfile` and `app.py` that rely on
the instance cap for coherence go with that fix.

---

<a id="ki-13"></a>

## KI-13 — Re-authorization races the credential refresh

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_auth.py](../gmail_auth.py) — `def handle_oauth_callback(`, [gmail_auth.py](../gmail_auth.py) — `def _save_credentials(`, [gmail_auth.py](../gmail_auth.py) — `def _wrap_credentials_refresh(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

`_wrap_credentials_refresh` serializes refreshes under `_refresh_lock`, and
those refreshes write the new token back to the store. But
`handle_oauth_callback` assigns `self.creds` and saves without taking that
lock, and `_save_credentials` reads mutable `self.creds` rather than an
explicitly passed object. Two unsynchronized writers to the same token.

### Steps To Reproduce

`predicted, not run`

1. Hold a request in flight whose credentials are expired, so it refreshes.
2. Complete a new OAuth callback on another thread while that refresh runs.
3. The token store can end up holding the old refresh token, or a mix of the
   two. It should hold the newly authorized token.

### Example Scenario

You sign in again while a request is in flight on another thread. That request
refreshes the old credentials and, holding the refresh lock, writes them to the
token store after the callback has already stored the newly authorized token.
The store now holds the old refresh token. It can also interleave the other
way: the callback replaces `self.creds` while a refresh save is midway through
reading it, and the store gets a mix.

Under `min-instances=0` with one worker and eight threads this needs a
coincidence, but re-authorization is exactly when other requests are in flight,
because it usually follows a failure.

### Notes For A Fix

Take `_refresh_lock` around every credential replacement and every persist, not
just the refresh path, and make `_save_credentials(creds)` take the object to
save rather than reading `self.creds`. Then the only question is which write
wins, and the lock answers it.

[UNK-04](OPEN_QUESTIONS.md#unk-04) records that the existing serialization test
does not exercise concurrency, so this area has less coverage than it looks.
Write the concurrency test first.

---

<a id="ki-14"></a>

## KI-14 — The OAuth account check has no network timeout

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_auth.py](../gmail_auth.py) — `def _account_email_for(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

```python
    def _account_email_for(self, creds) -> str:
        """Look up the email address of the account behind credentials."""
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        return profile.get("emailAddress", "")
```

`authenticate()` gives every request a fresh `AuthorizedHttp` carrying a socket
timeout, so a blackholed connection cannot pin a worker thread. This call
bypasses all of it: no `http=`, no `requestBuilder`, so the client library's
default transport with no timeout.

It runs inside the OAuth callback, on the path that decides whether to save a
token.

### Steps To Reproduce

`predicted, not run`

1. Point the OAuth callback at a Gmail endpoint that accepts the connection
   and never answers (a fake transport in a test).
2. Complete a sign-in.
3. The callback request never returns. It should fail after
   `GMAIL_API_TIMEOUT` seconds.

### Example Scenario

A network path to Google stalls without resetting. The `getProfile` call hangs.
The gunicorn worker has eight threads; a few stuck sign-in attempts take a
meaningful share of them, and there is only one instance.

### Notes For A Fix

Reuse the transport factory `authenticate()` already builds. It is a closure
over `creds` and `timeout` today; lifting it to a small method that returns a
timeout-configured `AuthorizedHttp` for a given credential lets both call sites
use it, and removes the duplication at the same time.

---

<a id="ki-15"></a>

## KI-15 — The auth gate can be enabled while session cookies stay non-Secure

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [config.py](../config.py) — `SECURE_COOKIES = os.getenv(`, [app.py](../app.py) — `app.config["SESSION_COOKIE_SECURE"]`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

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

### Steps To Reproduce

`predicted, not run`

1. Start the app with `ALLOWED_USER_EMAIL` and `FLASK_SECRET_KEY` set and
   `SECURE_COOKIES` unset.
2. Sign in and inspect the session cookie.
3. It has no `Secure` attribute. The app should have refused to start.

### Example Scenario

A redeploy rebuilds the env vars from a shorter command line and drops
`SECURE_COOKIES`. Everything still works (Cloud Run serves HTTPS, the gate
still gates), so nothing looks wrong. The owner's session cookie, the one that
grants full mailbox access, can now be sent in clear text on any downgraded
request.

### Notes For A Fix

Make the invariant explicit where the others already live, in `Config`: require
`SECURE_COOKIES` whenever `ALLOWED_USER_EMAIL` is set or `APP_BASE_URL` is
`https://`, and raise the same way the secret-key check does. Keep an explicit
opt-out for testing the gate locally over HTTP, so the check is enforceable
rather than something to work around by unsetting the gate. The KI-22 fix
(1.2.1) added that kind of check for `ALLOWED_USER_EMAIL`; this one belongs
beside it in `Config`.

---

<a id="ki-18"></a>

## KI-18 — The local token file is written non-atomically and world-readable

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [token_store.py](../token_store.py) — `with open(self.path, "w") as fh:`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

### What Happens

```python
    def save(self, data: str):
        """Persist the token JSON."""
        with open(self.path, "w") as fh:
            fh.write(data)
```

Two problems in one line. `open(..., "w")` truncates the only copy of the token
before writing, so a crash or a full disk between truncate and write leaves an
empty or half-written `token.json` and no way back except a full re-auth. And
the file is created at `0666 & ~umask`, which is `0644` under the usual `022`.
`token.json` holds a refresh token granting full `gmail.modify` access.

The 1.2.1 review (gpt-6.2-sol:high) added a third: `open(..., "w")` follows a
symlink, so a link planted at the token path (or the local session-epoch path,
which uses the same class) truncates and overwrites its target. Atomic
replacement fixes this too, provided the temporary file is created with a
random name and `O_EXCL` (`tempfile.mkstemp`, mode `0600`) and then moved with
`os.replace()`: a fixed name such as `token.json.tmp` would follow a planted
link in the same way.

This is the local development path. Deployed, `GcsTokenStore` is used instead
and bucket IAM governs access.

### Steps To Reproduce

`predicted, not run` (the `0644` mode was observed in a checkout on
2026-09-04)

1. Delete `token.json` and sign in locally under a `022` umask.
2. Run `ls -l token.json`.
3. Observed mode `-rw-r--r--`. Expected `-rw-------`.

### Example Scenario

On a shared machine, another local account reads the project's `token.json`
and uses the refresh token to read the mailbox from anywhere, with no sign-in,
so no `login-event` line and no email alert. The tripwire only sees sign-ins
through the app.

### Notes For A Fix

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
explicit `os.chmod(self.path, 0o600)`, which also tightens an existing
`token.json` created the old way. The same store writes the local
`session_epoch` file, so it gets the fix for free.

---

<a id="ki-21"></a>

## KI-21 — A missing credentials file returns HTTP 200 and discloses its path

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `except FileNotFoundError as e:`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

```python
    except FileNotFoundError as e:
        logger.error(f"OAuth credentials file not found: {e}")
        return render_template("error.html", error=str(e))
```

Two things go wrong. `str(e)` includes the path, so the rendered page names
`/secrets/credentials.json`, and `/authorize` is in `AUTH_EXEMPT_ENDPOINTS`, so
any anonymous caller can read it. And no status code is returned, so Flask
sends 200: monitoring records a successful request for a service that cannot
authenticate anyone.

With `CREDENTIALS_FILE` unset, as in local development, the app looks for a
single `client_secret_*.json` instead. When it finds several, the error names
each file, and Google's download names carry the OAuth client ID and the
project number. Cloud Run sets `CREDENTIALS_FILE`, so the deployed app shows
only the mount path.

### Steps To Reproduce

`predicted, not run`

1. Start the app with `CREDENTIALS_FILE` pointing at a path that does not
   exist.
2. With no session, open `/authorize`.
3. The response is 200 and the page shows the path. It should be 503 with a
   generic message.

### Example Scenario

A Secret Manager mount fails on a new revision. The service is broken, but
Cloud Run's error-rate graph stays flat because every `/authorize` hit is a
200. The first sign is that sign-in does not work.

### Notes For A Fix

Log the detail, render the generic error page, and return 503: the service
really is unavailable, rather than the request being wrong. `@page_handler`'s
generic message is the model. The route is deliberately outside the decorator
because it must work before Gmail is initialized, so the fix is local to the
`except` block.

---

<a id="ki-29"></a>

## KI-29 — Edge cases in deploy.sh input handling and ignore rules

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [scripts/deploy.sh](../scripts/deploy.sh) — `done <<<"$list"`, [scripts/deploy.sh](../scripts/deploy.sh) — `require_format TOKEN_BUCKET`, [.gitignore](../.gitignore) — `deploy.env.*`
**Source:** gpt-6.2-sol:high, gemini-4-neon-high — phase review pass 2, personal-mode migration phase

### What Happens

A grouped entry: small gaps in the deploy script's own checks, each found by
review and read from the code. Rated High by the security floor, since two
touch information disclosure.

- **An empty API list stops the run.** `read_enabled_apis()` feeds the list
  through a here-string. An empty list still gives one blank line, the
  `[ -n "$api" ] && …` guard returns 1, and `set -e` ends the run with no
  message. Real gcloud cannot list zero APIs (Service Usage itself must be on
  for the call to work), so this is reachable only from a fake.
- **Long dotted bucket names are refused.** The `TOKEN_BUCKET` check caps the
  whole name at 63 characters. Google allows dotted names up to 222, with 63
  per part.
- **Two error paths still echo input.** An unknown key made of capitals is
  printed by name, and a bad `EXTRA_KEEP_APIS` entry is printed whole, comment
  included.
- **Ignore rules cover root-level dot variants only.** `.gitignore` and
  `.gcloudignore` miss `deploy.env~`, `.env~` and `token.json.bak`;
  `.dockerignore` matches its patterns at the root only.
- **A dry run cannot see resources behind a disabled API.** On a project where
  Monitoring or Secret Manager was turned off after setup, a dry run plans
  creates for resources that still exist, and can ask for `ALLOWED_USER_EMAIL`
  a real run would not need.

### Steps To Reproduce

`predicted, not run`

1. Write `deploy.env~` beside `deploy.env`, then run
   `git check-ignore --no-index deploy.env~`. It exits 1: the backup can be
   committed.
2. Set `TOKEN_BUCKET` to two 35-character parts joined by a dot. The run stops
   with "TOKEN_BUCKET is not valid".

### Example Scenario

An editor leaves `deploy.env~` beside the real file. `git add .` stages it, and
the owner's address reaches the repository.

### Notes For A Fix

Test each member in `tests/test_deploy_script.py`. Use `if [ -n "$api" ]` in
the loop. Check the bucket per dot-separated part. Print line numbers or
setting names, never values. Widen the patterns to `deploy.env*`, `.env*` and
`token*.json*` with the example files excepted, and add `**/` forms to
`.dockerignore`.

---

<a id="ki-30"></a>

## KI-30 — A token refresh that cannot reach Google sends the owner to sign in again

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_auth.py](../gmail_auth.py) — `self.logger.warning(f"Failed to refresh credentials: {e}")`
**Source:** gpt-6.2-sol:high — phase review pass 2, personal-mode migration phase

### What Happens

`needs_authorization()` refreshes expired credentials and catches every
exception:

```python
            except Exception as e:
                self.logger.warning(f"Failed to refresh credentials: {e}")
                return True
```

A network failure during that refresh therefore reads as "authorization
needed". `init_gmail()` raises `AuthorizationRequired`, so a page redirects to
Google's consent screen and an API route answers 401, instead of "Could not
reach Gmail". Rated High by the security floor, since it is in the OAuth path.

### Steps To Reproduce

`predicted, not run`

1. Start with a stored token that has expired and has a refresh token.
2. Make `Credentials.refresh()` raise `google.auth.exceptions.TransportError`.
3. Open a folder page. It redirects to `/authorize`; it should show the
   "Could not reach Gmail" page with 502.

### Example Scenario

The first request after a cold start comes while the network is flaky. The
phone shows Google's consent screen, and the owner signs in again for a
problem that would have cleared in seconds.

### Notes For A Fix

Catch only `google.auth.exceptions.RefreshError` there, which is what a
revoked or expired grant raises, and let `TransportError` propagate to the
handlers, which already describe it. Related: [KI-25](#ki-25).

---

<a id="ki-31"></a>

## KI-31 — The OAuth-client replacement steps can leave the old token in use

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Docs
**Where:** [README.md](../README.md) — `### Replace the OAuth client`
**Source:** gpt-6.2-sol:high, gemini-4-neon-high — phase review pass 2, personal-mode migration phase

### What Happens

The README's steps delete `token.json` from the bucket, then re-run the deploy
script. Three gaps:

- An old instance that refreshes its token during the rollout writes it back,
  so the new revision can start with the old client's token.
- Step 4 says the re-run starts a fresh revision, but "Check the deployment"
  says a re-run with no change may reuse the current one, and nothing in these
  steps changes the service.
- Step 3 names the default bucket, not a `TOKEN_BUCKET` override.

Rated High by the security floor, since it is about the token store.

### Steps To Reproduce

`predicted, not run`

1. Follow the steps while an old instance is serving and its token is near
   expiry.
2. After the redeploy, open the app. It may load without the consent screen,
   still on the old client's token.

### Example Scenario

The owner replaces a leaked client secret and believes the old grant is gone,
but the app keeps running on a token the old client issued.

### Notes For A Fix

Force a new revision explicitly (an env-var change such as a rotation date),
wait until it serves all traffic, then delete the token from the configured
bucket and sign in. Revoking the old client's grant at Google makes the order
not matter.

---

<a id="ki-36"></a>

## KI-36 — A token record of the wrong shape blocks recovery

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_auth.py](../gmail_auth.py) — `def _has_stored_refresh_token(`
**Source:** gpt-6.2-sol:high — phase review pass 1, release 1.2.1

### What Happens

A grouped entry: token-record parsing that assumes a JSON object.
`_has_stored_refresh_token()` and `_save_credentials()` call `.get()` on the
parsed value, and `_load_credentials()` hands it to a parser that needs a
mapping. A stored array, scalar or `null` raises `AttributeError` instead of
taking the recovery path that invalid JSON already takes.

### Steps To Reproduce

`predicted, not run`

1. Use an in-memory token store that returns `[]`.
2. Call `_has_stored_refresh_token()`. It raises; it should return False so a
   fresh consent can proceed.

### Example Scenario

A migration script or a hand edit stores a complete but wrong-shaped value,
such as `null`, in the GCS object. Every request fails with 500 and signing in
again cannot repair it.

### Notes For A Fix

Decode the record in one helper that requires a mapping and treats anything
else as no credential.

---

<a id="ki-32"></a>

## KI-32 — Settings `Config` accepts that weaken or break the auth gate

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [config.py](../config.py) — `SECRET_KEY = _secret_key`, [config.py](../config.py) — `ALLOWED_USER_EMAIL = (os.getenv(`
**Source:** gpt-6.2-sol:high — phase review pass 1, release 1.2.1

### What Happens

A grouped entry: values `Config` accepts at start-up that leave the gate
weaker than it looks, or lock the owner out.

- **The built-in debug key is accepted when supplied explicitly.** Setting
  `FLASK_SECRET_KEY` to the published debug fallback passes, even with
  `ALLOWED_USER_EMAIL` set. Anyone can then forge an owner session cookie.
- **Any non-empty owner value is accepted.** `deploy.sh` validates a new
  email, but start-up does not check the value delivered from an existing
  secret. A value such as `owner` boots a service that rejects the real
  account.

### Steps To Reproduce

`predicted, not run`

1. Import `config` with `ALLOWED_USER_EMAIL=owner@example.com` and
   `FLASK_SECRET_KEY` set to the debug fallback string. It imports cleanly; it
   should refuse.
2. Import it with `ALLOWED_USER_EMAIL=owner` and a random key. It imports
   cleanly; it should name the invalid setting.

### Example Scenario

A secret version is recreated by hand with a typo in the address. The service
deploys and passes its health check, and every sign-in is then rejected.

### Notes For A Fix

Refuse the fallback key and validate the email shape in `Config`, beside the
KI-22 check, with subprocess tests in `tests/test_cloud_run_config.py`.

---

<a id="ki-33"></a>

## KI-33 — The local server trusts any `Host` header

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `def get_redirect_uri(`
**Source:** gpt-6.2-sol:high — phase review pass 1, release 1.2.1

### What Happens

Locally the app runs ungated on loopback and Flask accepts any `Host` header.
A web page that rebinds its own DNS name to 127.0.0.1 (DNS rebinding) can then
make same-origin requests to the mailbox routes from the owner's browser.
Without `APP_BASE_URL`, `/authorize` also builds the OAuth callback from the
request host, though Google's redirect allowlist limits that part.

### Steps To Reproduce

`predicted, not run`

1. With the Flask test client and `FakeGmailManager`, request `/` with
   `Host: unrecognized.example.test`.
2. The page handler runs. It should be rejected before Gmail is touched.

### Example Scenario

The owner has the dev server running and opens a hostile page in another tab.
The page rebinds to 127.0.0.1 and reads message lists through the ungated app.

### Notes For A Fix

Set Flask's `TRUSTED_HOSTS` to the loopback names locally and the
`APP_BASE_URL` host when deployed, and test a foreign `Host` is refused.

---

<a id="ki-34"></a>

## KI-34 — Free-form error text can trigger the login alert

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `logger.error(f"OAuth callback failed: {e}")`, [scripts/login-alert.json](../scripts/login-alert.json) — `textPayload:`
**Source:** gpt-6.2-sol:high — phase review pass 1, release 1.2.1

### What Happens

The login alert matches the substring `login-event authenticated_user=`
anywhere in the app's stdout. `oauth2callback()` logs the text of any
exception, and OAuthLib errors can carry text from the callback's query. A
crafted callback can therefore fire a false sign-in alert, and the alert's
five-minute rate limit then suppresses the email for a real sign-in that
follows.

### Steps To Reproduce

`predicted, not run`

1. Feed the alert's filter two stdout lines: the real `login-event` line and
   `OAuth callback failed: … login-event authenticated_user=x …`.
2. Both match. Only the first should.

### Example Scenario

An attacker sends one crafted callback, then signs in with a stolen session
inside the five-minute window. The owner gets one alert email, which looks
like the attacker's own probe, and no second one.

### Notes For A Fix

Log the success event as a structured field and match it exactly, and log
only allow-listed OAuth error codes, never free-form exception text.

---

<a id="ki-37"></a>

## KI-37 — Edge cases in the fail-closed start-up check

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [config.py](../config.py) — `_public_signals = [`, [Dockerfile](../Dockerfile) — `CMD exec gunicorn`
**Source:** gpt-6.2-sol:high, gemini-4-neon-high — phase review pass 2, release 1.2.1

### What Happens

A grouped entry: configurations that are reachable from the network yet pass
the KI-22 check in `Config`, and test gaps around it. Each needs a setting the
documented deploy never makes.

- **The container's `HOST` and gunicorn's bind are two sources of truth.**
  The Dockerfile sets `HOST=0.0.0.0`, but gunicorn binds `0.0.0.0` on its own.
  Outside Cloud Run, `docker run -e HOST=127.0.0.1` (or an empty `HOST`)
  passes the check while gunicorn still listens on every interface. Plain
  `gunicorn app:app` outside a container with no `HOST` does the same.
- **`FLASK_DEBUG` is refused only for a non-loopback `HOST`.** Debug mode on
  loopback behind a reverse proxy with an `https` `APP_BASE_URL`, or with
  `K_SERVICE` set, still starts.
- **An `http` `APP_BASE_URL` naming a public host is not a signal.** A
  plain-HTTP reverse proxy in front of a loopback app passes.
- **`flask run` owns its own listener and debugger.** `--host 0.0.0.0
  --debug` bypasses both checks, and Flask treats `FLASK_DEBUG=1` as on where
  `Config` treats it as off.
- **`localhost` is trusted by name.** A resolver that maps it elsewhere would
  clear both checks.
- **Tests:** `test_dockerfile_sets_host_to_all_interfaces` matches the
  literal `ENV` line and stays green if a later line overrides it; no test
  checks the OAuth callback built from a padded `APP_BASE_URL`.

### Steps To Reproduce

`predicted, not run`

1. Build the image and run it with `-e FLASK_SECRET_KEY=x -e HOST=127.0.0.1
   -p 8080:8080` and no owner email.
2. It starts, and the published port serves the app ungated. It should refuse
   to start.

### Example Scenario

Someone runs the image on a home server, copies a `HOST=127.0.0.1` line from
a local `.env`, and forgets the owner email. The mailbox is open on the LAN.

### Notes For A Fix

Give the image one source of truth: bind gunicorn to `${HOST:-127.0.0.1}`
so `Config` and the listener cannot disagree. Refuse `FLASK_DEBUG` whenever
any public signal is present, not only a non-loopback `HOST`. Treat an
`APP_BASE_URL` whose host is not loopback as a signal whatever its scheme.
Resolve `localhost` to `127.0.0.1` before binding. Test the effective bind
and the callback URI.

---

<a id="ki-39"></a>

## KI-39 — A small hostile email can stall or restart the app

**Severity:** High
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `flags=re.IGNORECASE | re.DOTALL`, [Dockerfile](../Dockerfile) — `--timeout 120`
**Source:** claude-opus-5-6 — security review of the whole repo, 2026-12-22

### What Happens

`sanitize_html()` has no size or nesting limit, and two of its steps take
quadratic time on hostile input:

- **The `<script>` pattern.** `<script[^>]*>.*?</script>` rescans the rest of
  the body for every `<script>` that has no closing tag. The regex engine
  holds Python's global lock throughout, so no other thread runs.
- **Deep nesting.** html5lib slows down in the same way on unclosed tags such
  as `<div>` or `<b>`.

| Body | 50 KB | 100 KB | 200 KB |
| ---- | ----- | ------ | ------ |
| repeated `<script>` | 0.7 s | 2.7 s | 10.6 s |
| repeated `<div>` | 1.6 s | 6.6 s | 26.3 s |
| repeated `<b>` | 0.8 s | 3.1 s | 11.9 s |

In the `<script>` case the gunicorn worker also misses its heartbeat. Past the
120-second timeout gunicorn kills it, and it is the only worker. By
extrapolation that takes a body of about 700 KB. No mail is exposed.

### Steps To Reproduce

Run on 2026-12-22 on a Mac, against the real function:

1. Time `sanitize_html("<script>" * 25600)`, which is 200 KB. It took about
   11 seconds.
2. Serve a route that makes the same call under gunicorn with `--workers 1
   --threads 8 --timeout 4`, and request it.
3. Observed: the request failed, a normal request sent a second later waited
   4.4 seconds, and the log showed `WORKER TIMEOUT` and a new worker booting.

### Example Scenario

A filter labels a hostile newsletter `Read Later`. Each time the owner opens
it, every page hangs until the worker is killed and starts again. The message
page never loads, so it can't be deleted from there.

### Notes For A Fix

Refuse or truncate a body over a fixed size before any parsing, and show a
"too large to display" notice. A size cap alone still allows slow nesting at
200 KB, so limit depth too, or set the cap from measured time. Replace the
`<script>` regex with a linear scan, or drop the element and its text in a
bleach filter. Test each case in the table against a time budget.

---

<a id="ki-40"></a>

## KI-40 — A copied session cookie can be renewed forever

**Severity:** High
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `app.config["PERMANENT_SESSION_LIFETIME"]`, [app.py](../app.py) — `session["session_epoch"] = get_session_epoch()`
**Source:** claude-opus-5-6 — security review of the whole repo, 2026-12-22

### What Happens

The comment above `PERMANENT_SESSION_LIFETIME` says sessions expire "so a
leaked cookie doesn't grant access indefinitely". The seven days are a limit
on inactivity, not on age: Flask re-signs a permanent session on every
response, because `SESSION_REFRESH_EACH_REQUEST` defaults to on. Whoever holds
a copy keeps it alive by using it once a week.

`POST /logout` does not help. The session lives in the signed cookie, so
logout clears one browser's copy and every other copy stays valid. Only "Sign
Out All Devices" revokes them, and [KI-12](#ki-12) lists ways that can revert.

### Steps To Reproduce

Run on 2026-12-22 with the Flask test client and a controlled clock:

1. Sign in, then send the newest cookie again every six days. Observed: it
   still returned 200 on day 54. It should have been refused after day 7.
2. Copy a valid cookie, `POST /logout` with it, then send the copy to `/`.
   Observed: 200.
3. As a control, leave the first cookie unused until day 8. Observed: 302 to
   sign-in, as intended.

### Example Scenario

Someone copies the cookie from a shared or stolen laptop. The owner signs out
and assumes the week-long limit covers the rest. The copy can still read and
trash mail months later, and no login alert fires, because nobody signed in.

### Notes For A Fix

Store the sign-in time in the session at the OAuth callback and refuse, in
`enforce_auth_gate()`, any session older than a fixed limit or without the
field. Keep the inactivity limit as well. Correct the comment in `app.py`.
Whether logout should also revoke copies is a choice: that needs server-side
state, which "Decisions taken and not taken" in [AGENTS.md](../AGENTS.md)
declines for per-device revocation. Fix KI-12 first or alongside.

---

<a id="ki-10"></a>

## KI-10 — Offset pagination rescans the label and can skip or duplicate messages

**Severity:** Medium
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [app.py](../app.py) — `def _load_message_page(`, [gmail_manager.py](../gmail_manager.py) — `def get_label_messages(`, [static/js/message-management.js](../static/js/message-management.js) — `function initializeInfiniteScroll(`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption; app-triggered drift added in-session, 2026-12-02

### What Happens

`_load_message_page()` pages with a Python slice over the complete id list:

```python
def _load_message_page(label_path: str, offset: int = 0) -> dict:
    ...
    messages = gmail_manager.get_label_messages(label_path)
    chunk = messages[offset : offset + Config.MESSAGES_PER_PAGE]
```

`get_label_messages()` with `max_results=None` walks `nextPageToken` to the
end, 500 ids per call, and nothing caches the result. Two consequences:

- **Cost.** Showing messages 100–200 costs the same as showing 0–100, and both
  pay for the entire label, every time.
- **Correctness.** The numeric offset addresses a list that may have changed
  between requests. New mail at the head shifts everything down, so the next
  chunk repeats a message; a removal shifts the other way and a message is
  skipped.

The app triggers the skip itself. A bulk Delete or Remove from Read Later
removes cards from the page, but the sentinel's `data-next-offset` is not
reduced, so the next scroll fetch starts that many messages too far into the
shorter list.

### Steps To Reproduce

`predicted, not run`

1. Open a folder holding more than `MESSAGES_PER_PAGE` messages.
2. Select ten loaded cards and Delete them.
3. Scroll to load the next chunk.
4. Messages 101–110 of the original order never appear. Expected: the next
   chunk starts where the visible list ends.

### Example Scenario

A folder holds 3,000 messages. Opening it makes 6 `messages.list` round-trips
before a single summary is fetched. Scrolling to the bottom costs roughly 180
`messages.list` calls returning ids that are thrown away. Meanwhile you clear
twenty read newsletters with a bulk delete, and the next twenty messages are
skipped without any sign.

### Notes For A Fix

Page with Gmail's own `pageToken` instead of a numeric offset: the fragment
endpoint returns the next page token rather than `next_offset`, and
`static/js/message-management.js` carries it back. That fixes cost and the
external-change drift together, because a token addresses a position in
Gmail's own ordering. Check how a token behaves after the app's own removals
before relying on it for that case; the cheap client-side fix (reduce the
offset by the number of cards removed) may still be needed.

Two things it changes. `total_count` comes from `len(messages)` today and would
have to come from `get_label_counts()`. And the contract of
`/api/hierarchy/<path>/messages` changes, which the infinite-scroll code
depends on and which has no JavaScript test (see
[UNK-03](OPEN_QUESTIONS.md#unk-03)).

A caching-only fix (hold the id list in a `CacheStore` per label) removes the
repeat cost but not the skip-and-duplicate behavior, and adds a window where
the cached list is staler than the page claims. It is a smaller change, not a
complete one.

---

<a id="ki-11"></a>

## KI-11 — Select All past 100 messages makes every bulk action fail

**Severity:** Medium
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [app.py](../app.py) — `if len(message_ids) > 100:`, [static/js/message-management.js](../static/js/message-management.js) — `function initializeSelectAllButtons(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

The server caps a bulk request at 100 ids:

```python
    if len(message_ids) > 100:
        raise ValidationError(ErrorMessages.MAX_BULK_EXCEEDED)
```

The client has no matching limit. Infinite scroll appends cards without bound,
Select All selects every rendered checkbox, and the whole request is rejected.
Nothing is chunked and nothing partly succeeds.

The cap is also well below what Gmail supports: `batchModify` accepts up to
1,000 ids in one call, and the app already uses it.

### Steps To Reproduce

`predicted, not run`

1. Open a folder holding more than 100 messages and scroll once, so more than
   100 cards are loaded.
2. Press Select, Select All, then Mark as Read.
3. The alert says "Maximum 100 messages per bulk operation" and nothing
   changes. Expected: every loaded message is marked read.

### Example Scenario

You open a 400-message folder, scroll to the bottom to load it all, press
Select All, and press Mark as Read. You get the error and nothing is marked.
The only way through is to select 100 at a time by hand, four times, which is
what Select All exists to avoid.

### Notes For A Fix

Chunk on the client: split the selected ids into batches the server accepts,
send them in sequence, and combine the per-message results the bulk endpoints
already return. `applyBulkResultToDom` already handles partial results, so the
combined result has somewhere to go.

Raising the server cap toward Gmail's own limit is the other half, but do it
deliberately: the cap also bounds the work one request can ask for, and bulk
trash still sends one `trash()` per message through the batch endpoint.
Related: [KI-23](#ki-23) is the same button's other defect, and
[UNK-01](OPEN_QUESTIONS.md#unk-01) asks what these controls should act on in
the first place.

---

<a id="ki-08"></a>

## KI-08 — The label list never expires

**Severity:** Medium
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `def get_labels(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

```python
    def get_labels(self, use_cache: bool = True) -> List[Dict]:
        if use_cache and self._labels_cache is not None:
            return self._labels_cache

        results = self.service.users().labels().list(userId="me").execute()
        labels = results.get("labels", [])
        self._labels_cache = labels
        self._label_map_cache = {label["id"]: label["name"] for label in labels}
        return labels
```

`_labels_cache` is assigned in `__init__` and in `get_labels`, and nowhere
else. Nothing clears it, and it has no TTL, so the label list is frozen at
whatever Gmail returned on the first request of the process. `GMAIL_CACHE_TTL`
does not apply.

The two caches are also published in the wrong order: `_labels_cache` is set
first, so another thread can see labels as cached, skip the rebuild, and get
`{}` from `get_label_map()`. Summaries built in that window cache raw label
ids where names belong.

### Steps To Reproduce

`predicted, not run`

1. Open the app, so the label list is cached.
2. In Gmail, create `Media Archive/New` and file a message under it.
3. Reload `/browse/media-archive`. The folder does not appear until the
   process restarts. Expected: it appears within `GMAIL_CACHE_TTL`.

### Example Scenario

You add `Media Archive/Tech/AI` in Gmail and refresh the app. The folder does
not appear. It will not appear until Cloud Run cold-starts, which on
`min-instances=0` might be the next morning, or never during a busy day. The
same applies to renames and deletions.

### Notes For A Fix

Put the label list behind a `CacheStore` like the other three, so
`GMAIL_CACHE_TTL` governs it, or force a refresh when a label name fails to
resolve. [ARCHITECTURE.md](ARCHITECTURE.md) and the project `AGENTS.md`
describe the current behavior, so the fix must update both.

For the ordering, build both values locally and publish the map before the
marker the fast path reads:

```python
        label_map = {label["id"]: label["name"] for label in labels}
        self._label_map_cache = label_map
        self._labels_cache = labels      # published last
```

`app.py`'s `init_gmail()` already uses that publish-last idiom for `service`
and `gmail_manager`; match it. Related: [KI-26](#ki-26), where a label that
does not resolve renders as an empty folder.

---

<a id="ki-17"></a>

## KI-17 — Not-found and bad-request conditions get the wrong status

**Severity:** Medium
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [app.py](../app.py) — `def page_handler(`, [app.py](../app.py) — `def api_handler(`, [app.py](../app.py) — `def validate_message_ids(`
**Source:** gpt-5.6-sol — repo review, workflow adoption; transport-failure note from gpt-5.6-sol — phase review, KI-01/KI-02/KI-04 phase

### What Happens

Neither handler maps a not-found or a client error to its own status.

`page_handler` sends a Gmail 404 through `describe_gmail_failure()`, which
treats it like any other refusal. A hex-shaped message id that was deleted
elsewhere passes the route guard, `messages.get` raises 404, and the reader
sees "Gmail refused the request (HTTP 404)." with status 502 instead of "that
message is gone" with 404. `exceptions.py` defines `NotFoundError` mapped to
404; nothing raises it here.

`api_handler` does the same to client errors. `request.get_json()` raises
werkzeug's `BadRequest` or `UnsupportedMediaType` on malformed JSON or a wrong
content type. Those are `HTTPException`s, not `GmailAppError`s, so they fall
to:

```python
        except Exception as e:
            # Log the detail; return a generic message so internal exception
            # text (paths, library internals) never reaches the client.
            logger.error(f"Unexpected error in {func.__name__}: {e}")
            return api_error("An unexpected error occurred.")
```

which answers 500. A JSON list or integer body reaches `data.get(...)` and
raises `AttributeError` the same way, and an unhashable element in
`message_ids` fails later inside `dict.fromkeys`.

### Steps To Reproduce

`predicted, not run`

1. Open `/message/<id>` with a well-formed hex id that Gmail does not have,
   for example a message deleted forever from Trash.
2. The page says "Gmail refused the request (HTTP 404)." with status 502.
   Expected: a 404 page saying the message is gone.

(A message that is only in Trash still loads: trash is a label, so
`messages.get` succeeds.)

### Example Scenario

You open a bookmarked message whose Trash copy Gmail has since purged. The
page says Gmail refused the request, which reads as a fault rather than the
message being gone. Meanwhile the monitoring signal is wrong in both directions:
client mistakes inflate the 500 rate, and a real 500 is harder to spot.

### Notes For A Fix

Map Gmail's 404 to `NotFoundError` where the message is fetched, and let
`page_handler` render a 404 page for it.

For the API side, parse the body with `request.get_json(silent=True)` and raise
`ValidationError` when it is `None` or not a dict, and validate each id as a
hex string in `validate_message_ids` before anything downstream can choke on
it. `api_handler` should let `HTTPException` through rather than swallowing it.
`describe_gmail_failure()` in `app.py` is the place to add the 404 case.
Credential failure is a separate case: see [KI-25](#ki-25).

---

<a id="ki-09"></a>

## KI-09 — `GMAIL_MAX_RETRIES` controls almost nothing

**Severity:** Medium
**Likelihood:** Rare
**Path:** Happy Path
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `def retry_with_backoff(`, [config.py](../config.py) — `GMAIL_MAX_RETRIES = int(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

The configured retry count is inert. Every decorated method carries a bare
`@retry_with_backoff()`, which binds `max_retries=DEFAULT_MAX_RETRIES`, the
literal `3`, at import time:

```python
def retry_with_backoff(
    max_retries: int = DEFAULT_MAX_RETRIES,
    initial_delay: float = DEFAULT_RETRY_DELAY,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
):
```

`Config.GMAIL_MAX_RETRIES` (default 5, and set to 5 in `.env.example`) reaches
`GmailManager.__init__` and is stored as `max_retries`, but only
`_batched_fetch()` reads it. So the setting governs batch re-batching and
nothing else: not `get_labels`, not message listing or details, not single
writes, not `batchModify`. `config.py` and `README.md` both describe it as the
retry count for failed API calls. `GmailManager.request_timeout` is the same
kind of dead setting: it is stored and logged, and the real timeout is set in
`gmail_auth.py`.

Rated Rare: the defect is always present, but it only costs anything when
Gmail is already failing.

### Steps To Reproduce

`predicted, not run`

1. Set `GMAIL_MAX_RETRIES=0` and restart.
2. Fake a `get_labels` call that fails with 503 four times, then succeeds.
3. The call succeeds after four attempts. Expected: it fails after one.

### Example Scenario

You set `GMAIL_MAX_RETRIES=5` after seeing transient failures, restart, and
nothing changes: every path except batch re-batching still gives up after
three retries. A burst that trips Gmail's per-user rate limit is retried, but
only three times over about 7 seconds, which a per-minute quota can outlast.

### Notes For A Fix

Make retrying instance-aware rather than decoration-time: a helper method that
reads `self.max_retries`, or a decorator that resolves the count from `self`
at call time. `is_transient_http_error()` already decides what is retried.
Honour `Retry-After` when Gmail sends it, and add jitter so concurrent threads
do not retry in lockstep.

`max_retries` is stored on the class, so constructing a second `GmailManager`
changes the batch retry count seen by existing ones. Fix that in the same
pass. Do this together with [KI-24](#ki-24): the same redesign should decide
where retries happen and how long a request may spend on them.

---

<a id="ki-24"></a>

## KI-24 — Nested retries multiply attempts, and no request has a deadline

**Severity:** Medium
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `def retry_with_backoff(`, [gmail_auth.py](../gmail_auth.py) — `return httplib2.Http(timeout=timeout)`, [Dockerfile](../Dockerfile) — `--timeout 120`
**Source:** in-session code review, 2026-12-02

### What Happens

Decorated methods call other decorated methods, and each layer retries on its
own:

- `add_label` and `remove_label` call `_require_label_id`, which calls
  `get_labels`. Both are decorated.
- `get_label_messages` calls `get_label_id`, which calls `get_labels`.
- `_batched_fetch` calls the decorated `_execute_batch` once per chunk of 10,
  in sequence, and a chunk that fails after its retries does not stop the next
  chunk from trying.

Each attempt can wait the full socket timeout, `GMAIL_API_TIMEOUT` (60 s by
default). Nothing bounds the total time a request spends on retries. Cloud Run
ends a request after 300 s (the deployment sets no `--timeout`), and gunicorn's
`gthread` worker does not time out single requests, so a stuck request holds
one of the eight threads until the socket gives up.

### Steps To Reproduce

Run on 2026-12-02 against the current `retry_with_backoff`, with `time.sleep`
stubbed:

1. Decorate `inner()` so it always raises `socket.timeout`, and decorate
   `outer()` so it calls `inner()`.
2. Call `outer()`.
3. Observed: `inner` ran 16 times and `outer` 4 times. Expected: one layer of
   retries, 4 attempts in all.

### Example Scenario

Gmail's API accepts connections and stops answering. You open a folder. The
page needs 10 summary chunks; each chunk makes 4 attempts at up to 60 s each,
so the request could run for about 40 minutes. Cloud Run cuts it at 5 minutes
with a 504. You reload twice, and three of the eight threads are now stuck on
the same outage, so the rest of the app slows too.

### Notes For A Fix

Retry at one layer only. The natural layer is the outermost call that talks to
Gmail; inner helpers such as `get_labels` should not retry when called from a
method that already does. Then give each request a deadline, for example a
time budget checked before each retry and each chunk, so a dead upstream fails
fast with a 502 instead of a 504. Consider a short circuit-breaker: after a
whole chunk fails on transport errors, skip the remaining chunks and render
placeholders. Fix with [KI-09](#ki-09), since both change
`retry_with_backoff`. [UNK-08](OPEN_QUESTIONS.md#unk-08) asks whether retrying
writes is safe at all, which the same redesign should settle.

---

<a id="ki-25"></a>

## KI-25 — A revoked refresh token leaves the app failing with 500 until restart

**Severity:** Medium
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [app.py](../app.py) — `def init_gmail(`, [gmail_auth.py](../gmail_auth.py) — `def needs_authorization(`
**Source:** in-session code review, 2026-12-02

### What Happens

`init_gmail()` checks `needs_authorization()` only when it builds the service.
After that the service is cached for the life of the process:

```python
    global service, gmail_manager
    if service is not None:
        return
```

When the stored refresh token stops working (revoked in the Google account,
password change, or six months unused), the next access-token
refresh raises `google.auth.exceptions.RefreshError` inside a Gmail call. That
is neither an `HttpError` nor an `OSError`, so `@retry_with_backoff` re-raises
it at once, and the handlers turn it into a generic 500: "Something went
wrong." on pages and "An unexpected error occurred." on the API. Nothing drops
the cached service or sends the browser to `/authorize`, so every request
fails the same way until the owner visits `/authorize` by hand or the process
restarts.

### Steps To Reproduce

`predicted, not run`

1. Sign in, so the service is cached.
2. Revoke the app's access at <https://myaccount.google.com/permissions>.
3. Wait for the access token to expire (up to an hour), then open any folder.
4. Every page shows "Something went wrong." Expected: a redirect to
   `/authorize`.

### Example Scenario

You remove the app from your Google account's third-party access list while
cleaning up, then open the app on your phone. It shows "Something went wrong"
on every page. The fix (sign in again) is one click away, but nothing tells
you; the only clue is a `RefreshError` in the Cloud Run log.

### Notes For A Fix

Catch `RefreshError` in `page_handler` and `api_handler`, reset `service` and
`gmail_manager` under `_gmail_init_lock` (the OAuth callback already does
this), and treat it as `AuthorizationRequired`: redirect pages to
`/authorize`, answer the API with 401. A route test can drive it by having
`FakeGmailManager` raise `RefreshError`. [KI-17](#ki-17) is the wider status
mapping in the same two handlers; do them in one pass.

---

<a id="ki-26"></a>

## KI-26 — A label that does not resolve renders as an empty folder

**Severity:** Medium
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [app.py](../app.py) — `def hierarchy(`, [gmail_manager.py](../gmail_manager.py) — `def get_immediate_children(`
**Source:** in-session code review, 2026-12-02

### What Happens

`hierarchy()` never checks that `label_path` names a real label.
`get_immediate_children()` returns no children for an unknown name, and
`get_label_messages()` returns `[]` for one (by design: it is how an empty
label answers too). The page renders with status 200 and "No folders or emails
at this level."

So a misnamed `READ_LATER_LABEL` or `MEDIA_ARCHIVE_LABEL`, a label renamed in
Gmail, or a broken link ([KI-16](#ki-16)) all look exactly like an empty
folder. The bulk endpoints behave differently again: `_bulk_label_operation`
reports every message as failed, while the single-message routes raise
`NotFoundError` (404).

### Steps To Reproduce

`predicted, not run`

1. Start the app with `READ_LATER_LABEL=Read Latr`.
2. Open `/browse/read-later`.
3. The page says "No folders or emails at this level." Expected: a 404 page
   naming the label that does not exist.

### Example Scenario

You rename the Gmail label from `Read Later` to `Reading` and forget the Cloud
Run variable. The app's Read Later page now says your list is empty. You
assume the filters stopped working and spend time in Gmail looking for the
problem.

### Notes For A Fix

In `hierarchy()`, resolve the label first and raise `NotFoundError` when
`get_label_id()` returns `None`; let `page_handler` render it as 404 (the same
mapping [KI-17](#ki-17) needs). Do the same in the fragment endpoint. Pair with
[KI-08](#ki-08): with a frozen label list, a label created after start-up also
resolves to nothing, so the 404 should come after one forced label refresh, or
it will report "not found" for a label that exists.

---

<a id="ki-16"></a>

## KI-16 — Label names containing URL delimiters produce broken links

**Severity:** Medium
**Likelihood:** Rare
**Path:** Unusual Input
**Area:** Code
**Where:** [templates/hierarchy.html](../templates/hierarchy.html) — `<a href="/hierarchy/{{ crumb.path }}">`, [templates/hierarchy.html](../templates/hierarchy.html) — `<a href="/hierarchy/{{ child.name }}"`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

Label names are joined straight into `href`:

```html
        <a href="/hierarchy/{{ crumb.path }}">{{ crumb.name }}</a>
```

```html
        <a href="/hierarchy/{{ child.name }}" class="folder-card">
```

Jinja's autoescaping handles HTML entities, not URL encoding. A label
containing `#` truncates at the fragment, `?` starts a query string, and a
stray `%` can form an invalid escape sequence. Gmail allows all three in label
names. The infinite-scroll fetch does encode each segment, so only these two
links are affected.

### Steps To Reproduce

`predicted, not run`

1. In Gmail, create `Media Archive/C# Notes` and file a message under it.
2. Open Media Archive in the app and click the `C# Notes` folder.
3. The browser requests `/hierarchy/Media Archive/C`, and the page is empty.
   Expected: the folder's messages.

### Example Scenario

A label named `Media Archive/Tech/C# and .NET` renders as
`/hierarchy/Media Archive/Tech/C# and .NET`. The browser sends
`/hierarchy/Media Archive/Tech/C`, the app looks up a label that does not
exist, and the folder appears empty ([KI-26](#ki-26)). Nothing shows that the
link was the problem.

### Notes For A Fix

Build both links with `url_for("hierarchy", label_path=...)`, which
percent-encodes the path. Check the other direction too: the route is
`<path:label_path>`, so Flask decodes it back, but `%` in a label name is worth
a round-trip test. Add a fixture label containing `#`, `?`, `%` and a space to
the route tests.

---

<a id="ki-20"></a>

## KI-20 — Auto-mark-as-read waits for every remote image

**Severity:** Low
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [templates/message.html](../templates/message.html) — `window.addEventListener('load', function() {`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

```javascript
window.addEventListener('load', function() {
    initMessageStatus({
        messageId: MESSAGE_ID,
        onAutoMark: async () => {
            await markAsRead(MESSAGE_ID);
            await refreshMessageStatus();
        }
    });
});
```

`window.load` fires only after every subresource has finished, including the
email's remote images inside the iframe. Until then the status has not loaded,
the three-second timer has not started, and both toggles stay disabled and
read "Loading...". The navigation setup was already moved to
`DOMContentLoaded` for this reason; the status and auto-mark path was not.

### Steps To Reproduce

`predicted, not run`

1. Open a message whose body references an image on a host that accepts the
   connection and never answers.
2. Watch the read/unread toggle.
3. It stays disabled until the browser gives up on the image. Expected: it
   enables as soon as the status call returns.

### Example Scenario

A newsletter references a tracking pixel on a slow host. The toggles sit
disabled for many seconds, and the message is marked read much later than the
documented "after 3 seconds", or never if you leave first.

### Notes For A Fix

Move the handler to `DOMContentLoaded`, alongside `initializeNavigation`. The
status call is a network round-trip of its own and does not need the images.
Base the three seconds on when the message rendered rather than on subresource
completion. `tests/js/message-status.test.js` covers `initMessageStatus`
itself; the change is in the template's wiring. Related:
[ENH-04](ENHANCEMENTS.md#enh-04) would stop loading those images at all.

---

<a id="ki-27"></a>

## KI-27 — Edge cases in the folder view's list controls

**Severity:** Low
**Likelihood:** Likely
**Path:** Happy Path
**Area:** Code
**Where:** [static/js/message-management.js](../static/js/message-management.js) — `function refreshSenderFilter(`, [static/js/message-management.js](../static/js/message-management.js) — `function applyBulkResultToDom(`, [templates/message.html](../templates/message.html) — `document.referrer.includes('/browse/read-later')`
**Source:** in-session code review, 2026-12-02

### What Happens

A grouped entry: small defects in the client-side list controls, each read
from the code.

- **A click listener leaks per scroll chunk.** `refreshSenderFilter()` removes
  the filter dropdown and calls `initializeSenderFilter()` again, which adds a
  new `document` click listener each time. The old listeners keep references
  to removed dropdowns. Harmless at one chunk, wasteful after twenty.
- **The filtered count is overwritten after a bulk action.**
  `applyBulkResultToDom()` calls `updateVisibleCount()`, which writes
  "N of M Emails (Filtered)", and then `renderEmailsHeader()`, which replaces
  it with the label-wide total. With a sender filter on, the heading stops
  saying the list is filtered.
- **Remove from Read Later advances only from one URL.** The message page
  moves to the next message after Remove from Read Later only when the list
  URL or referrer contains `/browse/read-later`. Opened from
  `/hierarchy/Read Later` (the breadcrumb link) or a Read Later sub-label, it
  stays on the message. The bulk version has a matching gap: it removes cards
  only when the current label equals `READ_LATER_LABEL` exactly, so a sub-label
  keeps showing cards that left Read Later.

### Steps To Reproduce

`predicted, not run`

1. Open Read Later through its breadcrumb (`/hierarchy/Read Later`), open a
   message, and press Remove from Read Later. The page stays on the message.
   Expected: it advances, as it does from `/browse/read-later`.
2. In a folder, filter by one sender, select one card and press Mark as Read.
   The heading changes from "N of M Emails (Filtered)" to the label total.

### Example Scenario

You work through Read Later by opening it from the breadcrumb, and each
removal leaves you on the message you just removed, so you press Back after
every one. The same session shows the wrong heading after the first bulk
action.

### Notes For A Fix

Keep the members separate in the fix but test them together: each is a jsdom
test in `tests/js/`. For the listener, register the outside-click handler once
in `initialize()`. For the heading, call `updateVisibleCount()` after
`renderEmailsHeader()`. For Read Later, decide membership from the label
(`currentLabel` saved in the nav context, compared with `readLaterLabel` and
its `/`-prefixed sub-labels) rather than from URL text.

---

<a id="ki-19"></a>

## KI-19 — An in-flight read can repopulate the cache after a write invalidates it

**Severity:** Low
**Likelihood:** Rare
**Path:** External Interference
**Area:** Code
**Where:** [gmail_manager.py](../gmail_manager.py) — `class CacheStore:`, [gmail_manager.py](../gmail_manager.py) — `def get_message_summaries(`
**Source:** gpt-5.6-sol — repo review, workflow adoption

### What Happens

Reads fetch and then store; writes invalidate. Nothing orders the two. Thread A
fetches a message's metadata, thread B marks it read and removes its cache
entry, then thread A stores the response it fetched before the change. The
stale state stays cached for the full TTL.

### Steps To Reproduce

`predicted, not run`

1. In a test, start `get_message_summaries()` and pause it after the batch
   response arrives but before it stores the summary.
2. Run `mark_as_read()` for the same message on another thread.
3. Let the first call finish. The cache holds the pre-change summary.
   Expected: no entry, or the new state.

### Example Scenario

You mark a message read from the folder view while another tab is loading the
same folder. The other tab's in-flight fetch lands after the invalidation and
re-caches the message as unread. The bold subject comes back on the next
render and stays for up to `GMAIL_CACHE_TTL`, 900 seconds by default.

Rated Low because one user with one instance rarely produces the interleaving,
and the visible effect is a stale unread dot rather than a wrong action.

### Notes For A Fix

A per-key generation counter is the standard answer: record the generation when
the read starts, bump it on every invalidation, and store the response only if
the generation is unchanged. `CacheStore` would carry the counter alongside the
value. Do this only if the stale-state reports become real, since the machinery
costs more than the symptom.
