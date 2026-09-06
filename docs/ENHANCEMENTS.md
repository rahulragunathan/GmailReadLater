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
| ------- | ------- |
| **High** | Closes a gap hit during real use. |
| **Medium** | Worth doing when the area is already open. Removes a sharp edge or a duplication. |
| **Low** | Tidying. Do it while passing through. |

**Anything security-related is rated at least High**, the same floor
[KNOWN_ISSUES.md](KNOWN_ISSUES.md) applies. A security enhancement is not
optional tidying just because nothing is broken yet.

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
| --- | --- | --- | --- | --- |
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

1. `npm install --save-dev vitest@latest`. The current major pulls `vite` 7
   and `esbuild` 0.25+, clearing #1–#5.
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
  currently pulls the manifests and `node_modules` into it.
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

**This must cover CSS, not just `<img>`.** The sandboxed iframe
passes `<style>` blocks and inline styles through unparsed, so
`background:url(...)`, `cursor:url(...)` and `@font-face` are all fetch points
an `<img src>` rewrite never sees. CSS is also a *better* tracker than an image:
a conditional rule reports client characteristics rather than just the open —

```css
@media (prefers-color-scheme: dark) { body { background: url(https://t/dark) } }
@media (max-width: 700px)           { body { background: url(https://t/narrow) } }
```

each fetch telling the sender the reader's theme or viewport. An implementation
that stops at `<img>` would leave the wider channel open while appearing to
close the feature.

### Notes for the work

`sanitize_html` already allow-lists attributes and carries an `img` `src`
predicate (`_img_attribute_allowed`), so rewriting `src` is a small change
there. The CSP would need `img-src` narrowing to match. Keep the placeholder's
dimensions from the original `width`/`height` so the layout does not jump when
images load.

The CSS half needs a URL policy applied to stylesheet and inline-style text,
which is the one piece of CSS parsing the iframe design otherwise avoids. Since
[KI-06](KNOWN_ISSUES.md#ki-06) needs to walk CSS `url()` for the same reason —
to stop email URLs reaching the app's own origin — the two should be done as one
pass with a single URL policy serving both privacy and same-origin protection.

---

<a id="enh-07"></a>

## ENH-07 — Drop the "App" suffix: rename everything to GmailReadLater

**Priority:** High · **Effort:** ~half a day for the repo and local names; ~1 day more if the Google Cloud project is migrated too
**Where:** the GitHub repository name, [README.md](../README.md), [CHANGELOG.md](../CHANGELOG.md), [package.json](../package.json), [docs/CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md), [docs/build_architecture_diagram.py](build_architecture_diagram.py) · **Regression net:** `pytest`, `npm test`
**Source:** owner request, 2026-09-06

### What it is

The running app already calls itself "Gmail Read Later".
[templates/base.html#L9](../templates/base.html#L9) sets that page title and
[static/manifest.json](../static/manifest.json) installs the PWA under that
name. The `App` suffix survives only in the names *around* the code: the
GitHub repository, the working folder, the docstrings, and the Google Cloud
project.

No module, class, function, route or template carries the name, so the rename
changes no behaviour and needs no test changes. What makes it more than a
find-and-replace is that the name is spread across three tiers with very
different costs.

**Tier 1 — inside the repository. Mechanical, about 30 lines.**

| Form | Count | Where |
| ------ | ------- | ------- |
| `Gmail Read Later App` / `Gmail Read Later application` | 17 | Module docstrings ([app.py#L2](../app.py#L2), [config.py#L5](../config.py#L5), [logger.py#L4](../logger.py#L4), [exceptions.py#L5](../exceptions.py#L5), [tests/conftest.py#L2](../tests/conftest.py#L2)), a log line ([app.py#L815](../app.py#L815)), [Dockerfile#L1](../Dockerfile#L1), [start_app.sh](../start_app.sh), and the heading or first line of README, CLAUDE.md, ARCHITECTURE.md, MOCKUPS.md |
| `GmailReadLaterApp` | 9 | The clone and `cd` lines in README, the project-structure block, the five CHANGELOG compare links, and the example path in [KI-18](KNOWN_ISSUES.md#ki-18) |
| `gmail-read-later-app` | 3 | The `name` field in [package.json](../package.json) and the two copies of it in `package-lock.json` |

Two files change by name rather than by content:
`GmailReadLaterApp.code-workspace`, and the diagram — the title string in
[docs/build_architecture_diagram.py#L239](build_architecture_diagram.py) means
`docs/architecture.drawio` and `docs/architecture.png` must be regenerated,
not hand-edited.

**Tier 2 — identities outside the repository, all under our control.**

- **The GitHub repository.** Renaming is one setting. GitHub redirects the old
  web and git URLs, so nothing breaks immediately, but it also releases
  `GmailReadLaterApp` for anyone else to claim, which would kill the redirect.
  So the local remote (`git remote set-url`) and the CHANGELOG compare links
  should be updated in the same pass rather than left on the redirect.
- **The working folder and its environments.** Both env directory names are
  derived from the project path, so `~/Python-Envs/GmailReadLaterApp` and
  `~/Node-Envs/GmailReadLaterApp` move with the folder, and the `.venv` and
  `node_modules` symlinks must be repointed.
- **Claude Code's per-project state** is keyed by the absolute project path,
  so the folder rename orphans this project's history and memory unless that
  directory is renamed to match.

**Tier 3 — Google Cloud. Renaming in place is impossible; migrating is not.**

Nothing in Google Cloud can be renamed. The project ID `gmailreadlaterapp` is
fixed at creation (only the display name is editable), and bucket names are
likewise immutable. So the only route to a clean `gmailreadlater` project is a
**new project, a full rebuild inside it, a cutover, and deleting the old one.**

That is a migration, not a blocker. Most of it is already written down: the
"One-time setup" section of
[CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md) is exactly this procedure,
because it was written to be run against an empty project. Attach billing,
enable the four APIs, create the bucket, create the three secrets, bind the
four IAM roles, `gcloud run deploy`, set `APP_BASE_URL`. Perhaps an hour of
commands, all of them idempotent and all of them recoverable.

Four things sit outside that script and carry the actual cost:

- **The OAuth consent screen must be built and published again**, and this is
  the one step with an external dependency. The app requests `gmail.modify`,
  a restricted scope, and
  [GMAIL_SETUP.md](GMAIL_SETUP.md) records why the screen must reach "In
  production": left in Testing, Google expires the refresh token after seven
  days and the app demands a weekly re-login. The current project cleared that
  bar some time ago. Whether a *new* project can still publish an unverified
  app on a restricted scope as easily is not something the repository can
  answer — **check it in the console before committing to the migration**, because
  a verification queue would stall the whole item indefinitely. Everything
  else here is reversible in minutes; this is not.
- **Every existing token dies.** A new project means a new client ID, and
  tokens are per-client. The drill is already step 1.4 of the deployment doc:
  replace `credentials.json`, delete the local `token.json`, sign in once
  locally, copy the fresh token into the new bucket. Fifteen minutes, and the
  failure mode is a re-login rather than data loss.
- **The custom domain has to be cut over.** `readlater.rahulragunathan.com` is
  a Cloud Run direct domain mapping with auto-managed TLS
  ([CHANGELOG.md](../CHANGELOG.md)). Moving it means deleting the mapping on
  the old service, creating it against the new one, repointing DNS, and
  waiting for a fresh certificate. The domain is the bookmark on the phone and
  iPad, so this is the only window where the app is actually unavailable.
  Worth noting that the domain **already reads `readlater`** — the public
  identity needs no rename at all.
- **The login tripwire must be rebuilt**: the alerting policy matching
  `login-event` and its email notification channel, which needs verifying
  again in the new project. Step 6 of
  [CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md) now carries the policy as
  an applyable JSON file, so this is two commands rather than an archaeology
  exercise. Only the `notificationChannels` ID and the project ID inside it
  change.

Two things carry over unchanged. The Cloud Run service is already
`gmail-read-later`, and the three secrets (`gmail-oauth-client`,
`gmail-flask-secret`, `gmail-allowed-email`) carry no suffix either, so both
keep their names in the new project.

Rollback is reasonable. Keep the old project running and untouched until the
new one has served real traffic for a week; `gcloud projects delete` then soft
deletes for 30 days, so even the final step is reversible.

### Why it matters

Consistency of naming, nothing more: the product says one thing and the
repository says another, and every new doc has to pick one. Rated High at the
owner's request. Measured against the scale at the top of this file it is
closer to tidying, and nothing depends on it.

What that rating has to survive is the gap between the tiers. Tier 1 and Tier 2
are half a day and carry no risk. Tier 3 is a Google Cloud migration that
touches the live OAuth client, the token store and the custom domain, for no
functional gain whatsoever — the only thing it buys is that
`gcloud config set project` stops saying `gmailreadlaterapp`.

So the tiers are separable, and the item should be *scoped* before it is
started:

| Scope | Cost | Result |
| --- | --- | --- |
| Tiers 1 and 2 only | ~half a day, no risk | Repo, GitHub and local folders are clean. Deployment docs still say `gmailreadlaterapp`. |
| All three tiers | Above, plus a day of migration and a consent-screen unknown | Nothing anywhere says `App`. |

Doing Tiers 1 and 2 alone is a complete, coherent piece of work, and it leaves
Tier 3 available later without any rework. That is the recommended split unless
the deployment documentation reading `gmailreadlaterapp` is itself the thing
that grates.

### Notes for the work

- One branch, `feature/enh-07-rename`, carrying nothing else. A rename diff is
  reviewed by skimming, so anything hidden in it will not be seen.
- **Do not touch the string "Read Later" on its own.** It is the Gmail label
  name (`READ_LATER_LABEL`), the `/browse/read-later` route, and
  `readLaterLabel` in the JavaScript. Only the three forms in the table above
  are in scope; a broad replace on "Read Later" would break the label lookup
  against the live mailbox.
- **Settle the scope question first** (the table above), and if Tier 3 is in,
  check the consent-screen situation in the console before any other work
  starts. It is the only step that can fail in a way nothing else can unblock.
- Suggested order for Tiers 1 and 2: rename on GitHub, `git remote set-url`,
  then the in-repo text, then regenerate the diagram, and do the local folder
  and environment moves last — they break tooling paths while in flight.
- Tier 3, if taken, is a separate pass after Tiers 1 and 2 have landed. Build
  the new project alongside the old one and leave the old one serving until
  the new one is verified; move DNS last. Read the log-based metric and
  alerting policy out of the old project's console before deleting it, since
  no file in this repository describes them.
- Verification is the standard gate: `pytest`, `npm test`, `black` on the
  touched `.py` files, and markdownlint on the touched docs. Then one manual
  run to confirm `start_app.sh` and the header still read correctly.

---

<a id="enh-06"></a>

## ENH-06 — Dark mode, with a sun/moon toggle

**Priority:** Medium · **Effort:** ~half a session
**Where:** [static/css/style.css](../static/css/style.css), [templates/base.html](../templates/base.html), [app.py](../app.py) · **Regression net:** `tests/js/`, `tests/test_security_hardening.py`
**Source:** owner request during manual verification of the sandboxed-iframe phase, 2026-09-06

### What it is

The app has no dark mode at all. `:root` in `static/css/style.css` defines a
single light palette and `body` is hardcoded to `#f5f5f5`; there is no
`prefers-color-scheme` query, no `color-scheme` declaration, and no
`data-theme` attribute anywhere in the CSS, templates or JavaScript.

So this is not "add a toggle" — the toggle is the last step. The work is:

1. A dark value for each of the ten `:root` custom properties, plus the
   hardcoded `body` background.
2. A theme mechanism: `data-theme="dark"` / `"light"` on the root element, with
   `prefers-color-scheme` as the default when the attribute is absent. Define
   the light palette on bare `:root` so nothing depends on a media query alone.
3. Persistence in `localStorage`, applied before first paint so the page does
   not flash light then switch.
4. The control itself — a sun/moon button in the header in
   `templates/base.html`, with an `aria-label` that reflects the current state.
5. JS to drive it, in a nonced `<script>` block. The CSP has no
   `'unsafe-inline'` for `script-src`, so an inline `on*=` handler will not run.

### Why it matters

It is a reading app, used for newsletters, often in the evening. Everything
else in the interface is already themed through custom properties, so the
palette work is mechanical rather than invasive.

### Notes for the work

**The email body is already handled and must stay that way.** The iframe
preamble (`MESSAGE_FRAME_PREAMBLE` in `app.py`) pins the message to a white
sheet regardless of how the app is styled, deliberately: emails assume a light
background and auto-darkening their content is a lossy transform. Dark mode
themes the chrome *around* the message. Do not extend theming into the iframe.

Two things worth checking while in there. The `.loading-overlay` uses
`rgba(0, 0, 0, 0.5)`, which reads differently against a dark ground. And
`docs/MOCKUPS.md` documents the colour scheme — it will need the dark values
alongside the light ones.

A browser-level check is not needed; a jsdom test can assert that the toggle
flips `data-theme` and that the choice survives a reload, which is the whole
behaviour.
