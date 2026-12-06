# Phase Record

The phase in flight, and only that. It is overwritten at each phase start
and reset to "No phase in flight." by the phase's last commit.

---

| Key | Value |
| --- | --- |
| Phase | Personal-mode migration |
| ORIGIN_URL | `git@github.com:rahulragunathan/GmailReadLaterApp.git` |
| ORIGIN_PUSH_URL | `git@github.com:rahulragunathan/GmailReadLaterApp.git` |
| HOST | github |
| REPO | `rahulragunathan/GmailReadLaterApp` |
| REPO_ID | |
| DEFAULT_BRANCH | main |
| PHASE_BRANCH | `feature/personal-mode-migration` |
| MERGE_METHOD | squash |
| PR | |
| Release | |

## What the phase does

Moves the app to a new Google Cloud project set up in Google Auth Platform
Personal mode, with a re-runnable `scripts/deploy.sh` that also keeps only
the needed Google APIs enabled. Renames the repository to `GmailReadLater`
(ENH-07) and brings the docs and the architecture diagram up to date.
