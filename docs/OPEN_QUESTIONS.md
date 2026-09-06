# Open Questions

Things not yet settled, decisions first. [ROADMAP.md](ROADMAP.md) carries the
one-line index; this file carries the reasoning.

These are not work items. Each is a decision waiting to be made, a gap in what
the tests prove, or a risk knowingly carried. An entry that turns out to
describe defined wrong behavior with a known fix is a bug — move it to
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

Each entry has a stable ID. When one is settled it leaves this file: into the
code plus a CHANGELOG entry if it changed anything, into KNOWN_ISSUES or
ENHANCEMENTS if it became work, or into "Decisions taken and not taken" in
[CLAUDE.md](../CLAUDE.md) if the answer was to do nothing. IDs are never
reused.

## Kind

| Kind | Means |
| ------ | ------- |
| **Decision** | The code does something defensible, but nobody has chosen whether it is right. Asks for an answer. |
| **Verification** | The behavior is probably correct and nothing proves it. Asks for a test, or a deliberate acceptance. |
| **Risk** | Known, understood, accepted for now. Asks for nothing until circumstances change. |

Kind is not a severity, so the "security is at least High" floor that
[KNOWN_ISSUES.md](KNOWN_ISSUES.md) and [ENHANCEMENTS.md](ENHANCEMENTS.md) apply
has nothing to attach to here. Instead, a security-related question is marked
**Security** on its `Kind` line, and those are settled before the others.

IDs are never reused, so a gap in the numbering means a question was answered
and removed. UNK-02 asked whether the repository should carry a licence; it was
settled by adding an MIT `LICENSE`, and the record is in
[CHANGELOG.md](../CHANGELOG.md).

---

<a id="unk-01"></a>

## UNK-01 — Should the list controls act on the whole label, or on what is loaded?

**Kind:** Decision
**Where:** [static/js/message-management.js:192-353](../static/js/message-management.js#L192-L353), [static/js/message-management.js:570-808](../static/js/message-management.js#L570-L808)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

Random, Select All, sort, group-by-sender and the sender filter all operate on
the DOM. For a label with more than `MESSAGES_PER_PAGE` messages, that is the
first 100 cards plus whatever infinite scroll has appended — not the label.
Meanwhile the header shows the label-wide total from `get_label_counts()`, so
a subset operation looks label-wide.

Random makes the mismatch clearest. The handler prefers rendered cards and only
falls back to a `messageIds` array:

```javascript
                const messageCards = document.querySelectorAll('.message-card:not(.filtered-out)');
                if (messageCards.length > 0) {
                    ...
                } else if (messageIds.length > 0) {
```

`templates/hierarchy.html` never passes `messageIds`, so it defaults to `[]`
and that branch is unreachable. "Random" in a 1,000-message folder therefore
picks from the 100 most recent.

There are two coherent answers and the code currently sits between them.
Client-side operation on the loaded page is honest and cheap, but the labels
have to say so — "Sort loaded", "Select all loaded (100)". Label-wide operation
is what the words already promise, and it needs server-backed endpoints: a
random-id endpoint, server-side sorting, and a way to select a label rather
than a list of ids.

**What settles it:** decide which of the two the app is for. If it is the
loaded page, relabel the controls and delete the dead `messageIds` parameter.
If it is the label, that is real work and becomes an `ENH-nn`. Related:
[KI-11](KNOWN_ISSUES.md#ki-11) is what happens today when Select All meets the
server's 100-id cap.

---

<a id="unk-04"></a>

## UNK-04 — Is the credential refresh actually serialized?

**Kind:** Verification · **Security**
**Where:** [tests/test_gmail_auth.py:333-343](../tests/test_gmail_auth.py#L333-L343), [gmail_auth.py:266-284](../gmail_auth.py#L266-L284)
**Source:** gpt-5.6-sol — repo review, workflow adoption

The test named for it asserts one thing, and that thing is trivially true:

```python
    def test_wrapped_refresh_is_serialized(self, tmp_path):
        ...
        auth._wrap_credentials_refresh(creds)
        # The wrapper exposes the lock it serializes on
        assert auth._refresh_lock.locked() is False
```

It never starts two refreshes, so it cannot observe mutual exclusion. It would
pass if `_wrap_credentials_refresh` stopped using the lock entirely, as long as
the attribute still existed. The name claims coverage the body does not
provide, which is worse than no test: it makes the area look checked.

Lock-serialized refresh is one of the things
[CLAUDE.md](../CLAUDE.md) lists under thread safety, and it runs under gunicorn
with eight threads.

**What settles it:** two threads coordinated with a barrier, asserting the
critical sections never overlap — for instance by recording entry and exit
timestamps in the wrapped refresh and checking the intervals are disjoint.
While there, cover the refresh-versus-callback interleaving that
[KI-13](KNOWN_ISSUES.md#ki-13) describes; writing that test is the natural
first step of fixing it.

---

<a id="unk-05"></a>

## UNK-05 — Is CSRF protection actually enforced?

**Kind:** Verification · **Security**
**Where:** [tests/conftest.py:170-177](../tests/conftest.py#L170-L177)
**Source:** gpt-5.6-sol — repo review, workflow adoption

Every Flask test runs with `WTF_CSRF_ENABLED` off, which is the right default
for testing route logic. The consequence is that no test proves the production
configuration rejects anything: not a POST with no token, not one with an
invalid token, on any of the mutation endpoints, `/logout`, or `/logout-all`.

CSRF protection is listed in [CLAUDE.md](../CLAUDE.md) and in
[ARCHITECTURE.md](ARCHITECTURE.md) as a security property of the app. Nothing
currently prevents a change from removing it silently — an endpoint added
without the decorator, or a `csrf.exempt` added for convenience.

**What settles it:** a second client fixture with CSRF enabled, and a handful
of tests asserting rejection without a token and acceptance with one — one
JSON endpoint and one form POST is enough to cover both shapes. It is a small
amount of work for a property that is otherwise entirely unverified.

---

<a id="unk-06"></a>

## UNK-06 — What proves the email iframe's isolation holds?

**Kind:** Verification · **Security**
**Where:** [templates/message.html](../templates/message.html), [gmail_manager.py](../gmail_manager.py)
**Source:** Fable 5.1 sanity-check review, 2026-09-02; sharpened by gpt-5.6-sol — plan review, sandboxed-iframe phase

The whole security argument for email CSS now rests on the browser's
document boundary rather than on the sanitizer. The invariants that now matter
are browser-level: no script execution inside the frame, no top-level
navigation, no access to the parent DOM or the app's stylesheet, an opened tab
with `window.opener === null`, and no cookie-bearing request to the app's own
origin.

pytest proves none of that. It can assert what `sanitize_html` returns and what
the route renders — which is now the less interesting half. The route
test parses the sandbox token set, so a stray `allow-scripts` would be caught,
but nothing proves the browser honours it.

Note the trap this leaves in the manual checklist: opening an email containing
`<script>` proves nothing, because the sanitizer strips it before the browser
sees it. A real check has to inject script into `srcdoc` past the sanitizer.
The sandboxed-iframe phase did that by hand, once.

One consequence worth naming: sizing to `scrollHeight` does not account for an
inner horizontal scrollbar's gutter, so a fixed-width newsletter wider than the
frame may show a permanent inner vertical scrollbar. `.message-body` used to
absorb that with `overflow-x: auto` at the card level. jsdom has no layout
engine and cannot see it.

**Observed once, 2026-09-06.** An inner vertical scrollbar appeared on a single
message. It spanned the full height of the frame, scrolled nothing, and did not
block the page's own scrollbar. Revisiting the same message later, it was gone.

That transience argues *against* the gutter explanation, which would predict a
persistent overhang of roughly the scrollbar's width on any message wide enough
to trigger it — not one that resolves itself between visits. A late-settling
measurement (an image or webfont arriving after the frame was sized, then
corrected on the next load from cache) fits the evidence better. Fixing "the
gutter" would therefore likely address the wrong cause, which is why nothing
was changed.

**What settles it:** either accept manual verification as the bar — the
checklist is short and the rendering path changes rarely — or add Playwright,
at the cost of a browser download and a slower suite. Revisit when the
rendering path next changes; one change verified by hand is reasonable, a
pattern of them is not.

---

<a id="unk-03"></a>

## UNK-03 — What does the JavaScript suite actually prove?

**Kind:** Verification
**Where:** [tests/js/random-nav.test.js](../tests/js/random-nav.test.js), [static/js/message-management.js](../static/js/message-management.js)
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

One test, covering the Random navigation context. Everything else on the client
is untested, and the client is where several of the misleading states in
KNOWN_ISSUES become visible:

- `applyBulkResultToDom` — removes nodes and recalculates the unread delta in
  place after a bulk action, including partial failures.
- The `IntersectionObserver` that drives infinite scroll: appending a chunk,
  the end-of-list case, and what happens when the fragment request fails.
- Selection past 100 ids ([KI-11](KNOWN_ISSUES.md#ki-11)).
- The sender filter and grouping rebuild.
- Message-page behavior: status-call failure, auto-mark timing, navigation
  after a delete that failed.

All of it is markup-coupled, so it drifts silently the moment a class name or a
template changes. The harness itself is fine — `readFileSync` plus `new
Function` into a jsdom DOM, driving the public `initializeMessageManagement()`
API — there is just almost nothing in it.

**What settles it:** a jsdom test per public interaction, `fetch` faked at the
boundary. Message-page logic sits inline in `templates/message.html` today and
would need extracting into a static module before it can be tested at all;
that extraction is the first step and worth doing on its own.

---

<a id="unk-08"></a>

## UNK-08 — Is retrying a trash call safe when the first attempt may have landed?

**Kind:** Verification
**Where:** [gmail_manager.py](../gmail_manager.py) (`delete_message`, `_modify_message`)
**Source:** gpt-5.6-sol — plan review, KI-01/KI-02/KI-04 phase

### The question

Closing [KI-01](../CHANGELOG.md) made single-message failures propagate, so
`@retry_with_backoff` now genuinely retries `delete_message`. That opens a
window the old swallow-and-return-False behavior never reached: Gmail applies
the trash, the response is lost to a 5xx or a dropped connection, and the
retry sends the same request again.

The plan reviewer predicted the retry would then fail with a 404 and report a
failure for a delete that actually worked. That specific outcome looks wrong:
`messages.trash` is idempotent — trashing an already-trashed message returns
200 and the message id keeps existing, since trash is a label change, not
`batchDelete`. So the retry should succeed and the user should see the truth.

What is missing is evidence. The HTTP fake in `tests/conftest.py` returns
whatever the test cans, so it cannot settle what Gmail actually does; only a
live call can.

### Why it is not filed as a bug

If the reviewer is right, the failure direction is the safe one. The user sees
an error for a delete that succeeded and reloads to find the message gone —
annoying, and strictly better than the pre-KI-01 behavior of reporting success
for a delete that failed. Nothing is lost either way, because the app never
uses permanent deletion.

### How to settle it

Trash a message twice in a row against the live API — a throwaway script using
the app's own credentials — and record the second response's status. A 200
closes this as accepted behavior. A 404 makes it a real (Low) bug, fixed by
treating a 404 on a trash retry as success, and the note belongs in
`_modify_message` where the retry decision lives.

---

<a id="unk-07"></a>

## UNK-07 — An unclosed `<style>` swallows the rest of the message

**Kind:** Risk
**Where:** [gmail_manager.py](../gmail_manager.py) (`sanitize_html`)
**Source:** Fable 5.1 sanity-check review, 2026-09-02

Now that `<style>` passes through, an email whose `<style>` block is never
closed takes the rest of the body with it as CSS text:

```text
sanitize_html('<style>a{color:red}<p>Hello world</p>')
-> '<style>a{color:red}<p>Hello world</p></style>'
```

The message renders with an empty body. This is html5lib's rawtext handling and
it is what browsers do with an unclosed `<style>` too, so a message that breaks
here breaks the same way in Gmail's own client.

Fidelity only, never security: rawtext ends at the first literal `</style>`,
which is exactly why the verbatim emission is safe.

**What settles it:** nothing, unless a real newsletter hits it. The fix would
be to close unterminated `<style>` elements before sanitizing — another
transformation ahead of the sanitizer, which is the shape of change that
introduced a bypass on this feature twice before. Not worth doing
pre-emptively.
