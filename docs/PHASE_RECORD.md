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
| PR | 6 |
| Release | v1.2.0 |

## What the phase did

Moved the app to a new Google Cloud project set up in Google Auth Platform
Personal mode, with a re-runnable `scripts/deploy.sh` that also keeps only
the needed Google APIs enabled. Dropped the "App" suffix (ENH-07; the
repository and folder renames follow the merge) and brought the docs and the
architecture diagram up to date.

Deviations from the plan, all from the cutover:

- The new project enforces Gmail's per-user quota of 6,000 units a minute,
  which the old one did not. A rate-limit 403 is now retried, and error
  pages say what failed (owner request).
- `.git` joined `.gcloudignore`, the dry run learned that an API it would
  enable is not ready yet, and two APIs Cloud Build turns on joined the
  allowlist.

Deployed from the branch as revisions 00001 to 00004; the final deploy from
`main` follows the merge.
