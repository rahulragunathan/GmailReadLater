# ROADMAP

<!-- Vocabulary: use "Done" (never "Implemented"). Status terms: Done | In Progress | Planned | Blocked. -->

**What's next.** This file holds only work that has not happened yet, at index
level. It does not describe what shipped or how the code works today.

| Looking for | Read |
| ------------- | ------ |
| Detail on an open bug | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) |
| Detail on a candidate enhancement | [ENHANCEMENTS.md](ENHANCEMENTS.md) |
| Detail on an open question | [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) |
| What already shipped | [CHANGELOG.md](../CHANGELOG.md) |
| How the code works now | [README.md](../README.md), [ARCHITECTURE.md](ARCHITECTURE.md), [AGENTS.md](../AGENTS.md) |
| The phase in flight | [PHASE_RECORD.md](PHASE_RECORD.md) |
| Ideas considered and dropped | "Decisions taken and not taken" in [AGENTS.md](../AGENTS.md) |

The tables below are **pointers, not summaries**: ID, title, rating, link.
Nothing is described twice.

An item's whole life is a move: it enters here and its supporting file
together, and on completion is deleted from both, with the record written into
the CHANGELOG release being prepared, or `[Unreleased]` where none is. An item
dropped rather than built moves to "Decisions taken and not taken". IDs are
never reused. Nothing here looks backward: completed phases are CHANGELOG
releases.

**Last Updated**: 2026-12-22 (KI-39 and KI-40 filed from a security review of
the whole repo)

## Status

The app is complete and in daily use on Cloud Run behind the app-level auth
gate. Nothing below is needed for it to keep working. The queue has three
clusters. First, one defect can act on mail the reader did not mean to touch
(KI-23), and two silently corrupt what a message shows (KI-05, KI-07); these
are the next fixes. Second, a set of deployment and session hardening items,
all High under the security floor and all Rare. Third, related
work on the folder view's list controls: KI-10 (offset pagination over a
changing list), KI-11 (selections larger than the bulk request limit), KI-23
(Select All ignores the sender filter) and UNK-01 (whether the controls act on
the whole label or on what is loaded). Further out, ENH-12 would turn the
newsletter archive into a searchable knowledge base; it depends on KI-05 and
KI-07.

## Known Issues

Most severe first, and within a severity the most likely first. Anything
security-related is rated at least High. Both scales and full detail in
[KNOWN_ISSUES.md](KNOWN_ISSUES.md).

| ID | Issue | Likelihood | Severity |
| ---- | ------- | ---------- | ---------- |
| [KI-35](KNOWN_ISSUES.md#ki-35) | Saved credentials lose their expiry, so every cold start refreshes | Almost Always | High |
| [KI-23](KNOWN_ISSUES.md#ki-23) | Select All includes messages hidden by the sender filter | Likely | High |
| [KI-05](KNOWN_ISSUES.md#ki-05) | Plain-text message bodies are parsed as HTML | Likely | High |
| [KI-07](KNOWN_ISSUES.md#ki-07) | Legacy-encoded and attachment-backed bodies render blank | Likely | High |
| [KI-06](KNOWN_ISSUES.md#ki-06) | Email URLs can still reach the app's own origin | Rare | High |
| [KI-12](KNOWN_ISSUES.md#ki-12) | "Sign Out All Devices" can silently revert | Rare | High |
| [KI-13](KNOWN_ISSUES.md#ki-13) | Re-authorization races the credential refresh | Rare | High |
| [KI-14](KNOWN_ISSUES.md#ki-14) | The OAuth account check has no network timeout | Rare | High |
| [KI-15](KNOWN_ISSUES.md#ki-15) | The auth gate can be enabled while session cookies stay non-Secure | Rare | High |
| [KI-18](KNOWN_ISSUES.md#ki-18) | The local token file is written non-atomically and world-readable | Rare | High |
| [KI-21](KNOWN_ISSUES.md#ki-21) | A missing credentials file returns HTTP 200 and discloses its path | Rare | High |
| [KI-29](KNOWN_ISSUES.md#ki-29) | Edge cases in deploy.sh input handling and ignore rules | Rare | High |
| [KI-30](KNOWN_ISSUES.md#ki-30) | A token refresh that cannot reach Google sends the owner to sign in again | Rare | High |
| [KI-31](KNOWN_ISSUES.md#ki-31) | The OAuth-client replacement steps can leave the old token in use | Rare | High |
| [KI-36](KNOWN_ISSUES.md#ki-36) | A token record of the wrong shape blocks recovery | Rare | High |
| [KI-32](KNOWN_ISSUES.md#ki-32) | Settings `Config` accepts that weaken or break the auth gate | Rare | High |
| [KI-33](KNOWN_ISSUES.md#ki-33) | The local server trusts any `Host` header | Rare | High |
| [KI-34](KNOWN_ISSUES.md#ki-34) | Free-form error text can trigger the login alert | Rare | High |
| [KI-37](KNOWN_ISSUES.md#ki-37) | Edge cases in the fail-closed start-up check | Rare | High |
| [KI-39](KNOWN_ISSUES.md#ki-39) | A small hostile email can stall or restart the app | Rare | High |
| [KI-40](KNOWN_ISSUES.md#ki-40) | A copied session cookie can be renewed forever | Rare | High |
| [KI-10](KNOWN_ISSUES.md#ki-10) | Offset pagination rescans the label and can skip or duplicate messages | Likely | Medium |
| [KI-11](KNOWN_ISSUES.md#ki-11) | Select All past 100 messages makes every bulk action fail | Likely | Medium |
| [KI-08](KNOWN_ISSUES.md#ki-08) | The label list never expires | Likely | Medium |
| [KI-17](KNOWN_ISSUES.md#ki-17) | Not-found and bad-request conditions get the wrong status | Likely | Medium |
| [KI-09](KNOWN_ISSUES.md#ki-09) | `GMAIL_MAX_RETRIES` controls almost nothing | Rare | Medium |
| [KI-24](KNOWN_ISSUES.md#ki-24) | Nested retries multiply attempts, and no request has a deadline | Rare | Medium |
| [KI-25](KNOWN_ISSUES.md#ki-25) | A revoked refresh token leaves the app failing with 500 until restart | Rare | Medium |
| [KI-26](KNOWN_ISSUES.md#ki-26) | A label that does not resolve renders as an empty folder | Rare | Medium |
| [KI-16](KNOWN_ISSUES.md#ki-16) | Label names containing URL delimiters produce broken links | Rare | Medium |
| [KI-20](KNOWN_ISSUES.md#ki-20) | Auto-mark-as-read waits for every remote image | Likely | Low |
| [KI-27](KNOWN_ISSUES.md#ki-27) | Edge cases in the folder view's list controls | Likely | Low |
| [KI-19](KNOWN_ISSUES.md#ki-19) | An in-flight read can repopulate the cache after a write invalidates it | Rare | Low |

## Enhancements

Highest priority first, security-related items at least High. Priority
definitions and full detail in [ENHANCEMENTS.md](ENHANCEMENTS.md).

| ID | Enhancement | Priority | Effort |
| ---- | ------------- | ---------- | -------- |
| [ENH-03](ENHANCEMENTS.md#enh-03) | Bind pending OAuth flows to the session | High | ~2 hours |
| [ENH-04](ENHANCEMENTS.md#enh-04) | Block remote images by default | High | ~2 days |
| [ENH-12](ENHANCEMENTS.md#enh-12) | A searchable newsletter knowledge base, with an MCP endpoint | High | several weeks |
| [ENH-06](ENHANCEMENTS.md#enh-06) | Dark mode, with a sun/moon toggle | Medium | ~half a session |
| [ENH-09](ENHANCEMENTS.md#enh-09) | Show attachments and inline images | Low | ~2 days |
| [ENH-11](ENHANCEMENTS.md#enh-11) | Revisit the code behind the dismissed CodeQL alerts | Low | ~half a day |

## Open Questions

Decisions first, then verification gaps, then accepted risks. Security
questions come first within their kind and are marked on their Kind line in
[OPEN_QUESTIONS.md](OPEN_QUESTIONS.md), which also holds the reasoning.

| ID | Question | Kind |
| ---- | ---------- | ------ |
| [UNK-01](OPEN_QUESTIONS.md#unk-01) | Should the list controls act on the whole label, or on what is loaded? | Decision |
| [UNK-04](OPEN_QUESTIONS.md#unk-04) | Is the credential refresh actually serialized? | Verification |
| [UNK-05](OPEN_QUESTIONS.md#unk-05) | Is CSRF protection actually enforced? | Verification |
| [UNK-06](OPEN_QUESTIONS.md#unk-06) | What proves the email iframe's isolation holds? | Verification |
| [UNK-03](OPEN_QUESTIONS.md#unk-03) | What does the JavaScript suite actually prove? | Verification |
| [UNK-08](OPEN_QUESTIONS.md#unk-08) | Is retrying a trash call safe when the first attempt may have landed? | Verification |
| [UNK-07](OPEN_QUESTIONS.md#unk-07) | An unclosed `<style>` swallows the rest of the message | Risk |
