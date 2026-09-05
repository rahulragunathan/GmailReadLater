# ROADMAP

**What's next.** This file holds only work that has not happened yet, at index
level. It does not describe what shipped or how the code works today.

| Looking for | Read |
|-------------|------|
| Detail on an open bug | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| Detail on a candidate enhancement | [ENHANCEMENTS.md](ENHANCEMENTS.md) |
| Detail on an open question | [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) |
| What already shipped | [CHANGELOG.md](../CHANGELOG.md) |
| How the code works now | [README.md](../README.md), [ARCHITECTURE.md](ARCHITECTURE.md), [CLAUDE.md](../CLAUDE.md) |
| Ideas considered and dropped | "Decisions taken and not taken" in [CLAUDE.md](../CLAUDE.md) |

The tables below are **pointers, not summaries** — ID, title, rating, link.
Nothing is described twice.

An item's whole life is a move: it enters here and its supporting file
together, and on completion is deleted from both, with the record written into
CHANGELOG `[Unreleased]`. An item dropped rather than built moves to "Decisions
taken and not taken". IDs are never reused. Nothing here looks backward —
completed phases are CHANGELOG releases.

**Last Updated**: 2026-09-04 (seeded from the first external repo review; security floor applied)

## Status

The app is complete and in daily use, deployed to Cloud Run on a custom domain
behind an app-level auth gate, with a login-alert tripwire. Nothing below is
required for it to keep working.

The queue is long because this is the first external review the repository has
had. Eleven of the 21 known issues are High: three because a failure is
reported as success or as an empty mailbox, and eight because they touch
security, which this project rates at least High on principle. The rest share
two root causes — exceptions swallowed rather than raised, and client controls
that act on a loaded page while claiming to act on a label.

Four of the five enhancements are High for the same reason. Only ENH-05 is
genuine tidying.

### Phases

No phase is in flight. The next one is a short pass over ENH-05 and
`start_app.sh`, then ENH-01.

## Known Issues

Most severe first. Anything security-related is rated at least High. Severity
definitions and full detail in [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

| ID | Issue | Severity |
|----|-------|----------|
| [KI-01](KNOWN_ISSUES.md#ki-01) | Single-message actions report success when Gmail rejected them | High |
| [KI-02](KNOWN_ISSUES.md#ki-02) | A failure to list messages renders as an empty folder | High |
| [KI-03](KNOWN_ISSUES.md#ki-03) | Email `class` and `id` attributes drive the app's own CSS | High |
| [KI-05](KNOWN_ISSUES.md#ki-05) | Plain-text message bodies are parsed as HTML | High |
| [KI-06](KNOWN_ISSUES.md#ki-06) | Relative image URLs in email make the browser call the app | High |
| [KI-12](KNOWN_ISSUES.md#ki-12) | "Sign Out All Devices" can silently revert | High |
| [KI-13](KNOWN_ISSUES.md#ki-13) | Re-authorization races the credential refresh | High |
| [KI-14](KNOWN_ISSUES.md#ki-14) | The OAuth account check has no network timeout | High |
| [KI-15](KNOWN_ISSUES.md#ki-15) | The auth gate can be enabled while session cookies stay non-Secure | High |
| [KI-18](KNOWN_ISSUES.md#ki-18) | The local token file is written non-atomically and world-readable | High |
| [KI-21](KNOWN_ISSUES.md#ki-21) | A missing credentials file returns HTTP 200 and discloses its path | High |
| [KI-04](KNOWN_ISSUES.md#ki-04) | A failed status lookup is reported as "read, not saved" | Medium |
| [KI-07](KNOWN_ISSUES.md#ki-07) | Legacy-encoded and attachment-backed bodies render blank | Medium |
| [KI-08](KNOWN_ISSUES.md#ki-08) | The label list never expires | Medium |
| [KI-09](KNOWN_ISSUES.md#ki-09) | `GMAIL_MAX_RETRIES` controls almost nothing, and 403 rate limits are not retried | Medium |
| [KI-10](KNOWN_ISSUES.md#ki-10) | Offset pagination rescans the label and can skip or duplicate messages | Medium |
| [KI-11](KNOWN_ISSUES.md#ki-11) | Select All past 100 messages makes every bulk action fail | Medium |
| [KI-16](KNOWN_ISSUES.md#ki-16) | Label names containing URL delimiters produce broken links | Medium |
| [KI-17](KNOWN_ISSUES.md#ki-17) | Not-found and bad-request conditions are reported as 500 | Medium |
| [KI-19](KNOWN_ISSUES.md#ki-19) | An in-flight read can repopulate the cache after a write invalidates it | Low |
| [KI-20](KNOWN_ISSUES.md#ki-20) | Auto-mark-as-read waits for every remote image | Low |

## Enhancements

Highest priority first, security-related items at least High. Priority
definitions and full detail in [ENHANCEMENTS.md](ENHANCEMENTS.md).

| ID | Enhancement | Priority | Effort |
|----|-------------|----------|--------|
| [ENH-01](ENHANCEMENTS.md#enh-01) | Render newsletter CSS inside a sandboxed iframe | High | ~1 session |
| [ENH-02](ENHANCEMENTS.md#enh-02) | Clear the npm dev-dependency alerts and stop them recurring | High | ~30 minutes |
| [ENH-03](ENHANCEMENTS.md#enh-03) | Bind pending OAuth flows to the session | High | ~2 hours |
| [ENH-04](ENHANCEMENTS.md#enh-04) | Block remote images by default | High | ~2 days |
| [ENH-05](ENHANCEMENTS.md#enh-05) | Correct the `get_message_summaries` type hint | Low | ~10 minutes |

## Open Questions

Decisions first, then verification gaps, then accepted risks, with
security-related questions ahead of the rest within each kind. Kind definitions
and the reasoning behind each in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).

| ID | Question | Kind |
|----|----------|------|
| [UNK-01](OPEN_QUESTIONS.md#unk-01) | Should the list controls act on the whole label, or on what is loaded? | Decision |
| [UNK-04](OPEN_QUESTIONS.md#unk-04) | Is the credential refresh actually serialized? | Verification · Security |
| [UNK-05](OPEN_QUESTIONS.md#unk-05) | Is CSRF protection actually enforced? | Verification · Security |
| [UNK-03](OPEN_QUESTIONS.md#unk-03) | What does the JavaScript suite actually prove? | Verification |
| [UNK-06](OPEN_QUESTIONS.md#unk-06) | How would the iframe isolation be proved once ENH-01 lands? | Verification |
| [UNK-07](OPEN_QUESTIONS.md#unk-07) | An unclosed `<style>` swallows the rest of the message | Risk |
