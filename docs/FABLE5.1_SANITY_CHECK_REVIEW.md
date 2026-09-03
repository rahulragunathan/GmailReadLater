# Sanity-check review and handoff (2026-09-02)

Reviewer: Claude Fable 5.1. Audience: the next session (Opus) that implements
this plan, and the owner reviewing it first.

This document answers three questions:

1. What happened on `feature/sanitize-style-blocks`, and what to do with it.
2. Where the repository stands against the current global CLAUDE.md and the
   `localclaude:phase-workflow` conventions, and what is truly necessary to
   change.
3. Which of the currently listed issues matter, and which do not.

It ends with a two-phase pathway and the guardrails that stop the last
session's failure from recurring.

## 1. Verified state

| Item | State |
|------|-------|
| `master` | `7bc7fcf`, clean. 147 pytest tests green, 1 vitest test green. |
| `feature/sanitize-style-blocks` | 8 commits ahead of `master`, pushed to origin. Based on `7bc7fcf`, so no rebase is needed. 154 pytest tests green, `black --check` clean. |
| Branch protection on `master` | None (`gh api .../branches/master/protection` returns 404). Landing path is **A: local merge**. Repo allows merge, squash and rebase; no auto-delete of branches. |
| External review CLIs | Both installed: `codex` (`/opt/homebrew/bin`) and `agy` (`~/.local/bin`). `/localclaude:review-checkpoint` can run with both reviewers. |
| Python env | `.venv` is already a symlink to `~/Python-Envs/GmailReadLaterApp` (matches the global standard). bleach 6.4.0. |
| Git tags | None. The repo has never cut a release. |
| Working tree noise | `GmailReadLaterApp.code-workspace` untracked (the branch's `.gitignore` adds `*.code-workspace`). `.superpowers/sdd/` is a self-ignored leftover from the abandoned session. |

## 2. What happened on `feature/sanitize-style-blocks`

Reconstructed from the transcript backup
(`Claude-Projects/Code/.../8fb825b2-....jsonl`, 2026-07-13 to 2026-07-19) and
from `.superpowers/sdd/progress.md`.

### The feature

The ROADMAP item "Sanitize `<style>` blocks". Newsletters that lay out with
CSS classes render broken because `sanitize_html()` strips `<style>` blocks.
The brainstorm rejected the ROADMAP's tinycss2 stylesheet-sanitizer idea and
chose a **sandboxed `srcdoc` iframe**: the browser's document boundary
isolates email CSS from the app, so `<style>` blocks and inline styles can
pass through and only `<script>` and `on*=` handlers need stripping. The
design spec and a 4-task plan are on the branch under `docs/superpowers/`.

The four tasks:

1. Server: allow `<style>`, pass inline CSS through, stop the serializer
   from escaping CSS text. **Done.**
2. Client: `static/js/message-frame.js` to size the iframe. **Not started.**
3. Wire-up: iframe in `templates/message.html`, CSS, `frame-src 'self'` in
   CSP, route test. **Not started.**
4. Docs, ARCHITECTURE and diagram. **Not started.**

### How Task 1 went

Three implementations of one function, each caught by review:

1. `0460000` allowed the tag. bleach's serializer then escaped `>` inside
   `<style>` (`a > span` became `a &gt; span`), breaking child combinators.
2. `dc15594` stashed `<style>` spans with a regex before bleach and reinserted
   them raw. Rejected: a regex defined the sanitizer boundary and the CSS
   never passed through bleach.
3. `13165e8` ran `html.unescape()` over bleach's output. A fresh review on
   2026-07-19 found a real **sanitizer bypass**: entities already in the
   source (`&lt;img onerror=...&gt;`) are not re-escaped by bleach, so the
   unescape materialized live markup outside `ALLOWED_TAGS`.
4. The final form, now committed in `f11afdc`, sets
   `_CLEANER.serializer.escape_rcdata = False` on a module-level `Cleaner`.
   html5lib ends rawtext at the first literal `</style>`, so verbatim emission
   cannot break out, and pre-existing entities stay escaped. I verified the
   attribute exists on bleach 6.4.0's vendored serializer. Regression tests
   for both bypass directions are in `tests/test_sanitize_html.py`.

One finding was never filed: an **unclosed `<style>`** swallows the rest of
the body as CSS text. Verified today:

```
sanitize_html('<style>a{color:red}<p>Hello world</p>')
-> '<style>a{color:red}<p>Hello world</p></style>'
```

Browsers do the same with an unclosed `<style>`, so this matches how the
email would render anywhere. Fidelity only, never security. Rate Low.

### Why the session spiralled

- **Subagents committed.** The `superpowers:subagent-driven-development`
  skill and the plan it executed both contain "commit" steps. Global
  CLAUDE.md says subagents never commit and the phase gate is uncommitted
  work. Three commits landed on the phase branch before any sign-off.
- **A subagent was resumed across days.** The same Task 1 agent (task id
  `a89005a63a04dbbb3`) was reused on 07-13, 07-14 and 07-19. By 07-19 its
  view of the repo (`13165e8` as HEAD, changes staged) no longer matched
  reality (you had committed `9494753` in between). It also cited a "don't
  commit, pause" instruction the coordinator had no record of, refused the
  coordinator's go-ahead, and the coordinator then argued with it.
- **Session limits interrupted mid-task** twice, and the work resumed with
  "Continue" on partial context.

The code that resulted is sound. The process was not.

### The one thing that matters about the branch

**Task 1 alone is a security regression.** It passes `<style>` and every
inline CSS property through because the iframe (Task 3) will contain them.
Without the iframe, email CSS lands in the app's own document and can
restyle or overlay app chrome. The branch must never be merged or deployed
in its current state. Tasks 1 and 3 land together or not at all.

## 3. Repository versus current conventions

What the global CLAUDE.md and the phase-workflow skill now require, and
where this repo stands. "Necessary" means the workflow cannot run without
it; "worthwhile" means it removes drift; "optional" can wait.

| # | Gap | Rating | Notes |
|---|-----|--------|-------|
| G1 | No `CHANGELOG.md` | Necessary | Every phase ends by cutting a release. `ROADMAP.md`'s "Completed" ledger is the raw material for a baseline release. |
| G2 | `ROADMAP.md` and `ARCHITECTURE.md` live at root | Necessary | Root holds only README, CLAUDE.md, CHANGELOG.md, LICENSE. `git mv` both to `docs/` and fix inbound links (README table and structure tree, CLAUDE.md structure tree, ARCHITECTURE's own relative links). |
| G3 | No `docs/KNOWN_ISSUES.md`, `ENHANCEMENTS.md`, `OPEN_QUESTIONS.md`; ROADMAP is prose, not a pointer index | Necessary | Seed from the templates in `~/.claude/localclaude-plugins/localclaude/skills/phase-workflow/`. Triage in section 4 below gives the IDs and ratings. |
| G4 | Project CLAUDE.md has no "Decisions taken and not taken" section | Necessary | The Firestore/FastAPI deferral reasoning, the rejected tinycss2 approach, the two rejected `<style>` implementations, offline reading, and push notifications all belong there. |
| G5 | Global git rules say `origin/main`; this repo's default is `master` | Necessary to record | Add one line to CLAUDE.md: default branch is `master`, landing path A (unprotected, local merge). Substitute `master` wherever the skill says `main`. |
| G6 | CLAUDE.md says the environment is `python3 -m venv .venv`; README and `docs/QUICKSTART.md` say the same; `start_app.sh` creates a real venv inside the repo when `.venv` is missing | Worthwhile | Reality is already the uv + `~/Python-Envs` symlink. Point setup docs at `standardize-python-envs.sh new` and `uv pip install`. Make `start_app.sh` refuse to create an in-repo venv, or delete the script. |
| G7 | Docs drift not checked since July | Worthwhile | `docs/QUICKSTART.md`, `docs/GMAIL_SETUP.md` (Jan 2026), `docs/MOCKUPS.md` (Dec 2025) predate Cloud Run and the current UI. Run the drift check; consider deleting MOCKUPS.md if it no longer matches the UI (decision for you). |
| G8 | ROADMAP "Known Issues" holds the Advanced Protection constraint and the OAuth token-lifecycle note | Worthwhile | Neither is a defect the code can fix. The mitigation checklist belongs in `docs/GMAIL_SETUP.md` or `docs/cloud-run-deployment.md`; the constraint gets one line in CLAUDE.md. |
| G9 | No `LICENSE` file at root, though README has a License section | Optional | Add the file or drop the section. |
| G10 | Stale project memory | Fixed today | The memory file said the July batch was still active. Updated to the current state. |
| G11 | Branch prefix `chore/` used once (`chore/roadmap-cleanup`) | Optional | Global rules allow only `feature/` and `bugfix/`. Nothing to fix retroactively; use `feature/` for the adoption phase. |

Not gaps: TDD harness exists for both Python and JS; the Gmail API is faked
at the HTTP boundary; `black` is the configured formatter; `.venv` is a
symlink; `.gitignore` already excludes `.venv/` and secrets.

## 4. Second opinion on the listed issues

Everything currently in `ROADMAP.md` plus the two items the abandoned
session added. Verdict, proposed filing, and why.

| Item | Verdict | File as | Why |
|------|---------|---------|-----|
| Sanitize `<style>` blocks | **Finish it.** The only open item that changes daily reading. | ENH-01, High, ~1 session | Design is sound and Task 1 is done. See section 5 for the plan gaps to close first. |
| Unclosed `<style>` swallows trailing content | Not worth work | UNK Risk, or drop | Matches browser behavior. Revisit only if a real newsletter hits it. |
| Email tracking protection (image proxy) | Not important now | ENH, Low, ~2 days | Real leak, but a single trusted user reading newsletters gets little from it, and the SSRF surface is the true cost. A block-images-by-default toggle is the cheap version if you ever want it. |
| Browser-level (Playwright) iframe isolation test | Not now | UNK Verification | Only if the rendering path churns again. Record it as a known gap in what tests prove. |
| IAP hardening | Not important | Drop to "Decisions not taken", or ENH Low | Auth gate, login alert and sign-out-everywhere already cover the threat. Possible $18/mo for a load balancer. |
| Login-audit view + per-device revocation | Not important | Drop to "Decisions not taken" | Needs a server-side session store for one user. |
| Gmail push notifications | Not applicable | Drop to "Decisions not taken" | Only meaningful with the deferred Firestore worker. |
| Offline reading (service worker) | Already rejected | "Decisions not taken" | iOS constraints. |
| Advanced Protection incompatibility | Not a code issue | Constraint in CLAUDE.md; runbook in docs | Cannot be fixed in code. The mitigation checklist is useful and should stay, in a docs file. |
| Firestore sync + FastAPI port | Deferred, reasoning recorded | "Decisions not taken" | The write-up already says "recorded so we don't re-litigate", which is exactly that section's purpose. |

Findings from this review that are not on any list yet:

| Finding | Rating | Where |
|---------|--------|-------|
| `feature/sanitize-style-blocks` is a security regression if merged before the iframe lands | Handle in Phase B | Section 2 |
| Plan Task 3 gives newsletter links no way to open: a sandbox without `allow-popups` opens links inside the iframe | Fix in the plan before executing | Section 5 |
| `start_app.sh` creates a real venv inside the Drive-synced repo | G6 | `start_app.sh:13` |
| Setup docs describe `python3 -m venv` | G6 | README.md:90, docs/QUICKSTART.md:16, CLAUDE.md:12 |

After adopting the workflow, the open queue is short: one High enhancement,
one Low enhancement, two open questions. That is the honest size of the
backlog.

## 5. Plan gaps in the `<style>` feature to close before executing

The spec and plan on the branch are good. Three things to change before
Opus executes Tasks 2 to 4.

1. **Strip every commit step and hardcoded trailer.** Plan steps "Format and
   commit" in Tasks 1, 2, 3 and 4 violate the phase gate, and they carry a
   hardcoded `Co-Authored-By: Claude Opus 4.8`. Replace each with "format
   and run the suites". Commits happen once, after sign-off, in the merge
   cycle.
2. **Let links open.** `sandbox="allow-same-origin"` blocks popups and
   top-level navigation, so a clicked newsletter link navigates the iframe
   itself, inside the app page. Add `allow-popups
   allow-popups-to-escape-sandbox` to the sandbox attribute and put
   `<base target="_blank" rel="noopener">` in the injected `srcdoc`
   preamble. Keep `allow-scripts` out; the invariant in the plan stands.
   Add this to the manual checklist: a link in a newsletter opens in a new
   tab.
3. **Retarget Task 4** at the new doc locations from Phase A:
   `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `CHANGELOG.md [Unreleased]`,
   and the CLAUDE.md Security section. Delete ENH-01 from ROADMAP and
   ENHANCEMENTS on completion instead of writing a "Completed" entry.

Also worth one external plan review (`/localclaude:review-checkpoint
plan`): the superpowers reviewers missed a bypass twice on this feature, and
the two external models have not seen the design yet.

## 6. Pathway

Two phases. Adoption first, because the feature phase's retrospective needs
CHANGELOG and the `docs/` roadmap files to exist.

### Phase A: Workflow adoption (docs and structure, patch release)

Branch: `feature/workflow-adoption`, created `--no-track` off
`origin/master`, pushed with `-u`. Landing path A.

1. Run `/localclaude:review-checkpoint repo` on `master` first. It reviews
   the current code and seeds the three supporting files with anything the
   external models find. Disposition every finding in the table.
2. `git mv ROADMAP.md docs/ROADMAP.md` and `git mv ARCHITECTURE.md
   docs/ARCHITECTURE.md`. Fix inbound links in README.md, CLAUDE.md, and the
   relative links inside ARCHITECTURE.md (its `docs/...` links become
   sibling links).
3. Create `CHANGELOG.md`. Suggested shape: an empty `[Unreleased]`, then
   `## [1.0.0] - 2026-07-12 — Baseline` holding the "Completed" ledger from
   the old ROADMAP as Added/Changed/Fixed entries. `package.json` already
   says 1.0.0. Tag `v1.0.0` at `7bc7fcf` during the merge cycle if you want
   the baseline marked.
4. Rewrite `docs/ROADMAP.md` from the template as a pointer index. Create
   `docs/KNOWN_ISSUES.md`, `docs/ENHANCEMENTS.md`, `docs/OPEN_QUESTIONS.md`
   from the templates with the filings from section 4 plus the review
   findings from step 1. Every entry rated, ordered by rating, with
   `<a id>` anchors and code links.
5. Project CLAUDE.md: add "Decisions taken and not taken" (section 4
   items); fix the environment line and structure tree; add the default
   branch and landing path note; keep the Security section true to
   `master` (styles still stripped until Phase B lands).
6. Setup docs: README install section, `docs/QUICKSTART.md`, and
   `start_app.sh` to the uv + symlink standard. Drift-check
   `docs/GMAIL_SETUP.md`, `docs/cloud-run-deployment.md`, `docs/MOCKUPS.md`;
   move the Advanced Protection mitigation checklist and the token-lifecycle
   note into the right docs file.
7. Retrospective per phase-workflow section 3. `/simplify` and
   `/code-review` have nothing to review in a docs-only phase; say so.
   Confirm both test suites still pass. Present the uncommitted tree and
   stop. Version: `1.0.1`, "Workflow adoption".
8. On sign-off: merge cycle, path A. Tag `v1.0.1`.

Effort: one session.

### Phase B: ENH-01, `<style>` blocks via sandboxed iframe (minor release)

Branch: `feature/enh-01-sanitize-style-blocks`, created `--no-track` off
`origin/master` after Phase A lands. Landing path A.

1. Bring Task 1 in **uncommitted**, so the phase gate is honest:

   ```bash
   git restore --source=feature/sanitize-style-blocks -- gmail_manager.py tests/test_sanitize_html.py docs/superpowers/
   ```

   Do not take the old branch's `ROADMAP.md` or `.gitignore` diffs. Re-add
   `*.code-workspace` to `.gitignore` by hand. Run `.venv/bin/python -m
   pytest`; expect 154 green.
2. Revise the plan per section 5. Run `/localclaude:review-checkpoint plan`
   on the revised plan and incorporate verified findings. Present the plan
   with its findings table for approval.
3. Execute Tasks 2 to 4 in the main agent with TDD. The work is three
   small files plus docs; it does not need subagents. If subagents are
   used anyway, the dispatch prompt must say "do not commit" and the plan
   must already have its commit steps removed.
4. Manual browser checklist from the plan, plus the new-tab link check. Do
   the empirical `frame-src` check in devtools.
5. Retrospective: `/simplify`, re-run suites, `/code-review high`,
   `/localclaude:review-checkpoint phase`, holistic docs pass, diagram
   regeneration with the `drawio` skill. Present uncommitted and stop.
   Version: `1.1.0`, "Newsletter CSS via sandboxed iframe".
6. On sign-off: merge cycle, tag `v1.1.0`, then delete the old branch both
   locally and on origin:

   ```bash
   git push origin --delete feature/sanitize-style-blocks
   git branch -D feature/sanitize-style-blocks
   ```

   Remove the leftover `.superpowers/sdd/` directory. Redeploy to Cloud
   Run per `docs/cloud-run-deployment.md`.

Effort: one to two sessions.

## 7. Guardrails for the next session

- **Subagents never commit.** Strip commit steps from any plan before
  dispatch. Prefer doing small tasks in the main agent.
- **Never resume a subagent from an earlier day.** Dispatch a fresh one with
  the current `git log -3` and `git status` in its prompt.
- **Verify repo state yourself** before acting on any agent's report of
  commits, HEAD, or staged changes.
- **Compact at task boundaries**, never mid-task. The last session lost
  context to two session-limit interruptions.
- **The phase gate is uncommitted work.** Check `git log origin/master..HEAD`
  is empty before presenting a phase.
- **Say `master`** where the skills say `main`.

## 8. Files consulted

- Repo: `master` and `feature/sanitize-style-blocks` (full diff, spec, plan,
  `.superpowers/sdd/progress.md`), `ROADMAP.md`, `ARCHITECTURE.md`,
  `CLAUDE.md`, README, `docs/`, test suites on both branches.
- Backups: `Claude-Projects/Code/.../8fb825b2-....jsonl` (the abandoned
  session), `8d849cba-....jsonl` (a 07-24 gsutil question, unrelated),
  `memory/` (stale July status). Nothing in `Claude-Projects/Plans/`
  references this repo.
- Conventions: global `~/.claude/CLAUDE.md`, the `phase-workflow` skill and
  its four templates.
