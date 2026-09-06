# Cloud Run Deployment

Deploys the app to Cloud Run in the existing GCP project
(`gmailreadlaterapp` — "Gmail Read Later App"), scale-to-zero, restricted
to the owner's Google account by the app-level auth gate.

## One-time setup

### 1. Create a Web-application OAuth client

The client must be a **Web application** type. A Desktop client cannot
register `https://` redirect URIs. If the project still has an old Desktop
client, create a Web one in the same project against the same consent screen
— no re-verification is needed. Setup detail: [GMAIL_SETUP.md](GMAIL_SETUP.md).

1. [Console → APIs & Services → Credentials](https://console.cloud.google.com/apis/credentials?project=gmailreadlaterapp)
   → **Create Credentials → OAuth client ID → Web application**, name it
   e.g. "Gmail Read Later (web)".
2. Add **Authorized redirect URIs** (add the Cloud Run one after step 5
   below when the URL is known):
   - `http://localhost:5000/oauth2callback`
   - `http://127.0.0.1:5000/oauth2callback`
3. Download the JSON and replace the local `credentials.json` with it.
4. Delete the local `token.json` and sign in once locally
   (`python app.py` → <http://127.0.0.1:5000>). Tokens are
   per-client, so the old Desktop-client token cannot be refreshed by the
   new client.

### 2. Enable APIs

```bash
gcloud config set project gmailreadlaterapp
gcloud services enable run.googleapis.com secretmanager.googleapis.com \
    cloudbuild.googleapis.com artifactregistry.googleapis.com
```

### 3. Token bucket + client secret

```bash
# Bucket for the OAuth token (survives restarts/scale-to-zero)
gcloud storage buckets create gs://gmailreadlaterapp-token \
    --location=us-central1 --uniform-bucket-level-access

# Seed it with the freshly minted local token (from step 1.4)
gcloud storage cp token.json gs://gmailreadlaterapp-token/token.json

# OAuth client JSON as a secret, mounted read-only into the container
gcloud secrets create gmail-oauth-client --data-file=credentials.json

# Flask session-signing key as a secret (not an inline env var, so it
# never lands in shell history or `gcloud run services describe`)
python3 -c "import secrets; print(secrets.token_hex(32))" \
    | gcloud secrets create gmail-flask-secret --data-file=-

# Owner email as a secret too (privacy, not security — the email is an
# identifier, not a credential; this just keeps it out of the plaintext
# env-var listing). Use printf, NOT echo, to avoid a trailing newline.
printf 'you@example.com' | gcloud secrets create gmail-allowed-email --data-file=-
```

### 4. Runtime service-account permissions

```bash
PROJECT_NUMBER=$(gcloud projects describe gmailreadlaterapp --format='value(projectNumber)')
SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

for SECRET in gmail-oauth-client gmail-flask-secret gmail-allowed-email; do
  gcloud secrets add-iam-policy-binding "$SECRET" \
      --member="serviceAccount:${SA}" --role="roles/secretmanager.secretAccessor"
done
gcloud storage buckets add-iam-policy-binding gs://gmailreadlaterapp-token \
    --member="serviceAccount:${SA}" --role="roles/storage.objectAdmin"
```

### 5. First deploy

Run from the project directory. Expect: a prompt to create an Artifact
Registry repo (answer Y), then a Cloud Build that takes a few minutes on
first run. `--source .` respects `.gitignore` via an auto-generated
`.gcloudignore`, so `credentials.json`/`token.json`/`.env` are never
uploaded.

```bash
gcloud run deploy gmail-read-later \
    --source . \
    --region us-central1 \
    --allow-unauthenticated \
    --min-instances=0 --max-instances=1 \
    --memory=512Mi \
    --set-secrets="/secrets/credentials.json=gmail-oauth-client:latest,FLASK_SECRET_KEY=gmail-flask-secret:latest,ALLOWED_USER_EMAIL=gmail-allowed-email:latest" \
    --set-env-vars="SECURE_COOKIES=true,TOKEN_GCS_BUCKET=gmailreadlaterapp-token,CREDENTIALS_FILE=/secrets/credentials.json"
```

Set the allowed email once in the `gmail-allowed-email` secret above (step
3); the auth gate rejects every other account.

(`--set-secrets` can expose a secret either as a mounted file — the
credentials JSON — or as an env var — `FLASK_SECRET_KEY` and
`ALLOWED_USER_EMAIL`. Those values never appear on the command line or in
the service's env-var listing.)

Then wire up the now-known URL:

```bash
URL=$(gcloud run services describe gmail-read-later --region us-central1 --format='value(status.url)')
gcloud run services update gmail-read-later --region us-central1 \
    --update-env-vars="APP_BASE_URL=${URL}"
echo "Add this to the web OAuth client's authorized redirect URIs:"
echo "${URL}/oauth2callback"
```

Add that `/oauth2callback` URI in the
[Credentials console](https://console.cloud.google.com/apis/credentials?project=gmailreadlaterapp).

### 6. Login alert

Every successful sign-in writes one structured line from `/oauth2callback`
(`app.py`, guarded by `TestLoginNotification` in
`tests/test_security_hardening.py`):

```text
login-event authenticated_user=you@example.com ip=203.0.113.7 user_agent='...'
```

A Cloud Monitoring **log-based alert** matches that marker and emails the
owner. This is the tripwire: the app cannot stop a stolen token being used,
but no sign-in happens without the owner hearing about it.

It is a log-based alert, not a log-based metric — the condition matches log
entries directly, so there is no metric to create and nothing to configure in
step 2. `logging.googleapis.com` and `monitoring.googleapis.com` are enabled
on new projects by default.

**Console path** (how the current one was made): Logs Explorer → run the
filter below → **Create alert** from the query.

```text
resource.type="cloud_run_revision"
resource.labels.service_name="gmail-read-later"
"login-event"
```

**Or apply it as a policy file**, which is the reproducible route and the one
to use when rebuilding in a fresh project:

```bash
# Create (or reuse) an email notification channel, then note its ID
gcloud beta monitoring channels create \
    --display-name="Gmail Read Later alerts" \
    --type=email \
    --channel-labels=email_address=you@example.com

# Fill CHANNEL_ID into login-alert.json below, then
gcloud beta monitoring policies create --policy-from-file=login-alert.json
```

```json
{
  "displayName": "Gmail Read Later — Login Event",
  "combiner": "OR",
  "enabled": true,
  "severity": "CRITICAL",
  "conditions": [
    {
      "displayName": "login-event log line",
      "conditionMatchedLog": {
        "filter": "resource.type=\"cloud_run_revision\" resource.labels.service_name=\"gmail-read-later\" \"login-event\""
      }
    }
  ],
  "alertStrategy": {
    "notificationRateLimit": { "period": "300s" },
    "autoClose": "3600s"
  },
  "notificationChannels": [
    "projects/gmailreadlaterapp/notificationChannels/CHANNEL_ID"
  ],
  "documentation": {
    "mimeType": "text/markdown",
    "content": "Someone completed OAuth sign-in to the Gmail Read Later app. Triggered by the `login-event` log line emitted at /oauth2callback success on Cloud Run. Expected cadence: ~once per device per 7 days (session lifetime), plus new devices / after logout."
  }
}
```

Two settings are deliberate. `notificationRateLimit` at 300s stops a burst of
sign-ins becoming a burst of email, and `autoClose` at 3600s closes the
incident an hour later, because a login is an event rather than a condition
that heals. Severity is CRITICAL so the mail is not filtered as routine.

Expect roughly one alert per device per seven days — the session lifetime —
plus one for each new device and each sign-in after a logout. Anything outside
that pattern is the alert doing its job.

## Verify the deployment

1. **Phone/iPad**: open the service URL → you're bounced to Google sign-in
   (expect the "Google hasn't verified this app" warning — Advanced →
   Continue) → home page loads. Browse a folder; speed should match local.
2. **Auth gate**: open the URL in a private window signed into a
   *different* Google account → after the OAuth dance it must show
   "not authorized", and `/api/...` calls without a session return 401.
3. **Token persistence**: `gcloud run services update gmail-read-later
   --region us-central1 --update-env-vars="DEPLOY_BUMP=1"` (forces a new
   revision) → reload the app → no re-login (session cookie + GCS token
   both survive).
4. **Add to Home Screen** on iOS: share sheet → Add to Home Screen → opens
   standalone with the app icon.
5. **Login alert**: the sign-in in step 1 should produce an email within a
   couple of minutes. If it does not, check the notification channel is
   verified — an unverified email channel accepts the policy and silently
   sends nothing.

Note: each *new browser* must complete the Google sign-in once — that's
the app login. The flow sends `prompt=select_account`, so the consent
screen only reappears when no refresh token is stored yet.

## Redeploying after code changes

This is the last step of a release, after the merge to `main`, the
`v<version>` tag and the branch cleanup.

```bash
gcloud run deploy gmail-read-later --source . --region us-central1
```

(Env vars and secrets persist across deploys.)

Run it from a **clean checkout of `main`**. `--source .` uploads the working
directory, not the tag, so uncommitted edits or a stale branch ship whatever
is on disk under the version number that was just tagged. `git status` before
deploying.

Confirm what landed by loading the site and reading the footer: it shows the
running version, so it must match the tag you just pushed. A footer showing
the previous version means the build did not take.

## How the pieces fit

- **Auth gate**: `ALLOWED_USER_EMAIL` makes every route require a session
  signed in as the owner; the OAuth callback verifies which account was
  authorized *before* saving a token, so strangers can neither browse nor
  poison the stored token. `/authorize`, `/oauth2callback`, `/logout` and
  static assets are the only ungated paths; `/logout` is a POST and still
  carries CSRF protection.
- **Token**: lives at `gs://gmailreadlaterapp-token/token.json`
  (`GcsTokenStore`); refreshed tokens are written back, so scale-to-zero
  and redeploys never force a re-login.
- **OAuth client JSON**: Secret Manager secret mounted at
  `/secrets/credentials.json`, read-only.
- **Login alert**: a Cloud Monitoring log-based alert matches the
  `login-event` line and emails the owner on every sign-in (step 6). It
  detects rather than prevents, and pairs with "Sign Out All Devices", which
  bumps a persisted session epoch and invalidates every session at once.
- **HTTPS**: Cloud Run terminates TLS; `SECURE_COOKIES=true` marks the
  session cookie `Secure`, and `ProxyFix` honors `X-Forwarded-Proto`.
- **Cost**: `min-instances=0` + one small instance ≈ $0/month at
  single-user traffic.

## Local development (unchanged)

`python app.py` — no gate (`ALLOWED_USER_EMAIL` unset), local
`token.json`, `http://127.0.0.1:5000` redirect URI.
