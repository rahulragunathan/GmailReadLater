# Open Questions

Things not yet settled, decisions first. [ROADMAP.md](ROADMAP.md) carries the
one-line index; this file carries the reasoning.

These are not work items. Each is a decision waiting to be made, a gap in what
the tests prove, or a risk knowingly carried. An entry that turns out to
describe defined wrong behavior with a known fix is a bug: move it to
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

Each entry has a stable ID. When one is settled it leaves this file: into the
code plus a CHANGELOG entry if it changed anything, into KNOWN_ISSUES or
ENHANCEMENTS if it became work, or into "Decisions taken and not taken" in
[AGENTS.md](../AGENTS.md) if the answer was to do nothing. IDs are never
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
**Security** on its `Kind` line, and those are settled before the others of
the same kind.

---

<a id="unk-09"></a>

## UNK-09 — How should personal identifiers be removed before the repository goes public?

**Kind:** Decision · **Security**
**Where:** [AGENTS.md](../AGENTS.md) — `This is a public repository`, [gmail_auth.py](../gmail_auth.py) — `def get_authorization_url(`
**Source:** handoff from a cloud session, 2026-12-04

The repository is private, but `AGENTS.md` calls it public, and the owner
plans to make it so. A scan of the files, all history and the pull-request
text found no secret: no token, credential or `.env` file was ever committed.
It did find personal identifiers. The values are left out here on purpose;
these commands find them:

| Finding | Find it with | Current files | History |
| --- | --- | --- | --- |
| The owner's personal Gmail address as commit author, which is also the account the app is locked to | `git log --all --format='%ae' \| sort \| uniq -c` | No | Yes |
| The same address in old deploy-doc and test content | `git log --all -S'@gmail.com' --oneline` | No | Yes |
| The live app's custom domain | `git grep -n 'readlater\.'` | Once, in a released CHANGELOG section | Yes |
| A second subdomain of the owner's personal domain | `git log --all -p`, searched for the owner's surname | No | Yes |
| A Tailscale (100.64.0.0/10) address in an example | the `gmail_auth.py` docstring cited above | Yes | Yes |
| The old GCP project ID, bucket and machine details | `git log --all -S'gmailreadlaterapp' --oneline` | Released CHANGELOG sections | Yes |

The commit email matters most: it names the Google account to phish to reach
the mailbox. The GCP names and machine details are not sensitive, since IAM
governs access. The service already accepts traffic from anyone, but
publishing the domain makes it easy for strangers to find, so fix [KI-22](KNOWN_ISSUES.md#ki-22) before the repository goes
public, whatever is decided here.

**What Settles It:** the owner picks one option.

- **A. Clean the current files only.** Replace the Tailscale address with a
  documentation address (`192.0.2.10`). Remove the domain from the released
  CHANGELOG note, which edits a released section and needs explicit
  go-ahead. Turn on GitHub's "Keep my email addresses private" and "Block
  command line pushes that expose my email", and commit as the
  `users.noreply.github.com` address from then on.
- **B. Rewrite history first.** `git filter-repo` with a mailmap for the
  author email and replace-text rules for the rest, then a force push with
  branch protection lifted briefly, then a fresh clone everywhere. GitHub
  keeps `refs/pull/<n>/head` for each pull request, and only GitHub Support
  can purge those, so the clean form of B is a **new public repository** built
  from the rewritten history, with this one kept private as the archive.

Either way, make the "public repository" sentence in `AGENTS.md` match the
truth at the time.

---

<a id="unk-01"></a>

## UNK-01 — Should the list controls act on the whole label, or on what is loaded?

**Kind:** Decision
**Where:** [static/js/message-management.js](../static/js/message-management.js) — `function initializeRandomEmail(`, [static/js/message-management.js](../static/js/message-management.js) — `function sortMessages(`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

Random, Select All, sort, group-by-sender and the sender filter all operate on
the DOM. For a label with more than `MESSAGES_PER_PAGE` messages, that is the
first 100 cards plus whatever infinite scroll has appended, not the label.
Meanwhile the header shows the label-wide total, so a subset operation looks
label-wide. Sorting by date ascending, for example, shows the oldest of the
loaded 100, not the oldest message in the folder.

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
picks from the 100 most recent. For a read-later list, that bias toward new
mail works against the feature's purpose: old saved items are never drawn.

There are two coherent answers, and the code sits between them. Client-side
operation on the loaded page is honest and cheap, but the labels have to say
so: "Sort loaded", "Select all loaded (100)". Label-wide operation is what the
words already promise, and it needs server-backed endpoints: a random-id
endpoint, server-side sorting, and a way to select a label rather than a list
of ids. A middle path is possible: make Random label-wide (one endpoint that
picks from the cached id list) and relabel the rest.

**What Settles It:** decide which of the two the app is for. If it is the
loaded page, relabel the controls and delete the dead `messageIds` parameter.
If it is the label, that is real work and becomes an `ENH-nn`. Either way,
[KI-23](KNOWN_ISSUES.md#ki-23) (Select All includes cards the filter hides) is
a defect under both answers and does not wait on this one.
[KI-11](KNOWN_ISSUES.md#ki-11) is what happens today when Select All meets the
server's 100-id cap.

---

<a id="unk-04"></a>

## UNK-04 — Is the credential refresh actually serialized?

**Kind:** Verification · **Security**
**Where:** [tests/test_gmail_auth.py](../tests/test_gmail_auth.py) — `def test_wrapped_refresh_is_serialized(`, [gmail_auth.py](../gmail_auth.py) — `def _wrap_credentials_refresh(`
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

Lock-serialized refresh is one of the things [AGENTS.md](../AGENTS.md) lists
under thread safety, and it runs under gunicorn with eight threads.

**What Settles It:** two threads coordinated with a barrier, asserting the
critical sections never overlap, for instance by recording entry and exit
timestamps in the wrapped refresh and checking the intervals are disjoint.
While there, cover the refresh-versus-callback interleaving that
[KI-13](KNOWN_ISSUES.md#ki-13) describes; writing that test is the natural
first step of fixing it.

---

<a id="unk-05"></a>

## UNK-05 — Is CSRF protection actually enforced?

**Kind:** Verification · **Security**
**Where:** [tests/conftest.py](../tests/conftest.py) — `app_mod.app.config["WTF_CSRF_ENABLED"] = False`
**Source:** gpt-5.6-sol — repo review, workflow adoption

Every Flask test runs with `WTF_CSRF_ENABLED` off, which is the right default
for testing route logic. The consequence is that no test proves the production
configuration rejects anything: not a POST with no token, not one with an
invalid token, on any of the mutation endpoints, `/logout`, or `/logout-all`.

CSRF protection is listed in [AGENTS.md](../AGENTS.md) and in
[ARCHITECTURE.md](ARCHITECTURE.md) as a security property of the app. Nothing
currently prevents a change from removing it silently: an endpoint added
without protection, or a `csrf.exempt` added for convenience.

**What Settles It:** a second client fixture with CSRF enabled, and a handful
of tests asserting rejection without a token and acceptance with one. One JSON
endpoint and one form POST cover both shapes. It is a small amount of work for
a property that is otherwise entirely unverified.

---

<a id="unk-06"></a>

## UNK-06 — What proves the email iframe's isolation holds?

**Kind:** Verification · **Security**
**Where:** [templates/message.html](../templates/message.html) — `sandbox="allow-same-origin`, [gmail_manager.py](../gmail_manager.py) — `class _LinkTargetFilter(`, [static/js/message-frame.js](../static/js/message-frame.js) — `var MAX_HEIGHT = 50000;`
**Source:** Fable 5.1 sanity-check review, 2026-09-02; sharpened by gpt-5.6-sol — plan review, sandboxed-iframe phase

The security argument for email CSS rests on the browser's document boundary
rather than on the sanitizer. The invariants that matter are browser-level: no
script execution inside the frame, no top-level navigation, no access to the
parent DOM or the app's stylesheet, an opened tab with
`window.opener === null`, and no cookie-bearing request to the app's own
origin.

pytest proves none of that. It can assert what `sanitize_html` returns and what
the route renders, which is the less interesting half. The route test parses
the sandbox token set, so a stray `allow-scripts` would be caught, but nothing
proves the browser honours it. `tests/js/message-frame.test.js` covers the
sizing logic in jsdom, which has no layout engine and no sandbox.

The manual checklist has a trap: opening an email containing `<script>` proves
nothing, because the sanitizer strips it before the browser sees it. A real
check has to inject script into `srcdoc` past the sanitizer. The
sandboxed-iframe phase did that by hand, once.

One consequence worth naming: sizing to `scrollHeight` does not account for an
inner horizontal scrollbar's gutter, so a fixed-width newsletter wider than the
frame may show a permanent inner vertical scrollbar.

**Observed once, 2026-09-06.** An inner vertical scrollbar appeared on a single
message. It spanned the full height of the frame, scrolled nothing, and did not
block the page's own scrollbar. Revisiting the same message later, it was gone.
That transience argues *against* the gutter explanation, which would predict a
persistent overhang on any message wide enough to trigger it. A late-settling
measurement (an image or webfont arriving after the frame was sized, then
corrected on the next load from cache) fits the evidence better. Fixing "the
gutter" would therefore likely address the wrong cause, which is why nothing
was changed.

**What Settles It:** either accept manual verification as the bar (the
checklist is short and the rendering path changes rarely) or add Playwright,
at the cost of a browser download and a slower suite. Revisit when the
rendering path next changes; one change verified by hand is reasonable, a
pattern of them is not. If [ENH-08](ENHANCEMENTS.md#enh-08) lands, a
Playwright job in CI becomes cheaper to keep.

---

<a id="unk-03"></a>

## UNK-03 — What does the JavaScript suite actually prove?

**Kind:** Verification
**Where:** [tests/js/](../tests/js), [static/js/message-management.js](../static/js/message-management.js) — `function applyBulkResultToDom(`
**Source:** gpt-5.6-sol, gemini-3.1-pro-high — repo review, workflow adoption

The suite has three files. Two of them are thorough:
`message-frame.test.js` covers iframe sizing, and `message-status.test.js`
covers the message page's status load, the toggles and the auto-mark timer.
The third, `random-nav.test.js`, is one test, and it is the only coverage of
`message-management.js`, which at about 1,100 lines is most of the client.
Untested there:

- `applyBulkResultToDom`: removes nodes and recalculates the unread delta in
  place after a bulk action, including partial failures.
- The `IntersectionObserver` that drives infinite scroll: appending a chunk,
  the end-of-list case, a failed fragment request, and the offset after
  removals ([KI-10](KNOWN_ISSUES.md#ki-10)).
- Selection: past 100 ids ([KI-11](KNOWN_ISSUES.md#ki-11)) and with a sender
  filter on ([KI-23](KNOWN_ISSUES.md#ki-23)).
- The sender filter and grouping rebuild ([KI-27](KNOWN_ISSUES.md#ki-27)).

On the message page, navigation, delete and Remove from Read Later still live
inline in `templates/message.html`, so they cannot be tested until they are
extracted the way `message-status.js` was.

All of it is markup-coupled, so it drifts silently the moment a class name or a
template changes. The harness itself is fine: `readFileSync` plus
`new Function` into a jsdom DOM, driving the public API.

**What Settles It:** a jsdom test per public interaction in
`message-management.js`, `fetch` faked at the boundary, written as each KI
above is fixed rather than as a separate sweep. Then extract the remaining
inline message-page script into a static module, as `message-status.js` was.

---

<a id="unk-08"></a>

## UNK-08 — Is retrying a trash call safe when the first attempt may have landed?

**Kind:** Verification
**Where:** [gmail_manager.py](../gmail_manager.py) — `def delete_message(`, [gmail_manager.py](../gmail_manager.py) — `def _modify_message(`
**Source:** gpt-5.6-sol — plan review, KI-01/KI-02/KI-04 phase

Single-message failures propagate, so `@retry_with_backoff` genuinely retries
`delete_message`. That opens a window: Gmail applies the trash, the response is
lost to a 5xx or a dropped connection, and the retry sends the same request
again.

The plan reviewer predicted the retry would then fail with a 404 and report a
failure for a delete that worked. That outcome looks unlikely:
`messages.trash` should be idempotent, because trash is a label change, not
`batchDelete`, and the message id keeps existing. So the retry should succeed
and the user should see the truth. What is missing is evidence. The HTTP fake
in `tests/conftest.py` returns whatever the test supplies, so it cannot settle
what Gmail does; only a live call can.

If the reviewer is right, the failure direction is the safe one: the user sees
an error for a delete that succeeded and reloads to find the message gone.
Nothing is lost either way, because the app never uses permanent deletion.
That is why this is a question and not a known issue.

**What Settles It:** trash a message twice in a row against the live API, with
a throwaway script using the app's own credentials, and record the second
response's status. A 200 closes this as accepted behavior. A 404 makes it a
real (Low) bug, fixed by treating a 404 on a trash retry as success in
`_modify_message`, where the retry decision lives. Settle it before the retry
redesign in [KI-24](KNOWN_ISSUES.md#ki-24), which decides where writes retry.

---

<a id="unk-07"></a>

## UNK-07 — An unclosed `<style>` swallows the rest of the message

**Kind:** Risk
**Where:** [gmail_manager.py](../gmail_manager.py) — `def sanitize_html(`
**Source:** Fable 5.1 sanity-check review, 2026-09-02

Because `<style>` passes through, an email whose `<style>` block is never
closed takes the rest of the body with it as CSS text:

```text
sanitize_html('<style>a{color:red}<p>Hello world</p>')
-> '<style>a{color:red}<p>Hello world</p></style>'
```

The message renders with an empty body. This is html5lib's rawtext handling and
it is what browsers do with an unclosed `<style>` too, so a message that breaks
here breaks the same way in Gmail's own client.

Fidelity only, never security: rawtext ends at the first literal `</style>`,
which is why the verbatim emission is safe.

**What Settles It:** nothing, unless a real newsletter hits it. The fix would
be to close unterminated `<style>` elements before sanitizing: another
transformation ahead of the sanitizer, which is the shape of change that
introduced a bypass on this feature twice before. Not worth doing
pre-emptively.
