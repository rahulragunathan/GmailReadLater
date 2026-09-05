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
   (`.venv/bin/python app.py` → http://127.0.0.1:5000). Tokens are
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

Note: each *new browser* must complete the Google sign-in once — that's
the app login. The flow sends `prompt=select_account`, so the consent
screen only reappears when no refresh token is stored yet.

## Redeploying after code changes

```bash
gcloud run deploy gmail-read-later --source . --region us-central1
```

(Env vars and secrets persist across deploys.)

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
- **HTTPS**: Cloud Run terminates TLS; `SECURE_COOKIES=true` marks the
  session cookie `Secure`, and `ProxyFix` honors `X-Forwarded-Proto`.
- **Cost**: `min-instances=0` + one small instance ≈ $0/month at
  single-user traffic.

## Local development (unchanged)

`.venv/bin/python app.py` — no gate (`ALLOWED_USER_EMAIL` unset), local
`token.json`, `http://127.0.0.1:5000` redirect URI.
