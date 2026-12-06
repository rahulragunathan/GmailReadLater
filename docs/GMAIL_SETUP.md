# Gmail API Setup

How to create the Google Cloud project, OAuth client, and Gmail labels the
app needs. The project uses Google Auth Platform **Personal mode**, which is
made for an app only its creator uses.

## 1. Create a Personal-mode project

Do this signed in as the Google account whose mailbox the app reads. In
Personal mode only the account that created the project can authorize the
app ([Google: Personal mode][personal]).

1. Open [Google Auth Platform → Personal][personal-console] and follow the
   steps. Google creates the project and its consent settings for you.
2. Rename the project if you like, for example to "Gmail Read Later". The
   project ID is assigned and cannot be chosen.
3. Turn on billing for the project. Cloud Run, Secret Manager and Cloud Build
   need it, even when usage stays inside the free tier.

An existing External or Internal project cannot be switched to Personal
mode, so a project made the older way has to be replaced, not converted.

Compared with an ordinary External app in Testing, Personal mode has no
publishing status, no test-user list, no verification, no "Google hasn't
verified this app" screen, and no 7-day expiry on refresh tokens
([Google: Personal mode][personal], [Google: app audience][personal-audience]).

A refresh token is still revoked by an account password change, six months of
disuse, or manual revocation at
[myaccount.google.com/permissions](https://myaccount.google.com/permissions).

## 2. Enable the Gmail API

Personal mode may leave some APIs off, and they then have to be enabled by
hand ([Google: Personal mode][personal]).

- **Deploying to Cloud Run:** skip this step. `scripts/deploy.sh` enables
  every API the app needs, and turns off the ones it does not.
- **Running locally only:** APIs & Services → Library → "Gmail API" →
  **Enable**.

## 3. Create the OAuth client

The app uses the **web** OAuth flow with a redirect URI, so the client must be
a **Web application** client. A Desktop client cannot register an `https://`
redirect URI and produces `redirect_uri_mismatch`.

1. Google Auth Platform → Clients → **Create client** → **Web application**.
2. Name it, for example "Gmail Read Later (web)".
3. Add these authorized redirect URIs:
   - `http://localhost:5000/oauth2callback`
   - `http://127.0.0.1:5000/oauth2callback`
   - `https://readlater.<your-domain>/oauth2callback`, the address you will
     deploy to (see [Deploy to Cloud Run](../README.md#deploy-to-cloud-run))
4. Click "Create", then download the JSON.
5. Save it in the project root **under the name Google gave it**,
   `client_secret_<id>.apps.googleusercontent.com.json`. The app and the
   deploy script both look for a single `client_secret_*.json` there, and
   stop with a clear error if there are none or several.

Tokens are per-client. If you replace the client, delete `token.json` and
sign in again; the old token cannot be refreshed by the new client.

[personal]: https://support.google.com/cloud/answer/15544987
[personal-console]: https://console.cloud.google.com/auth/overview/personal
[personal-audience]: https://support.google.com/cloud/answer/15549945
[app-oauth]: https://support.google.com/accounts/answer/7539956

## 4. Create the Gmail labels

The app reads two label trees, named by `MEDIA_ARCHIVE_LABEL` and
`READ_LATER_LABEL` in `.env`.

### Read Later — flat bookmarking

In Gmail's sidebar, click "Create new label" and name it "Read Later". Apply
it to anything you want to come back to. The app lists these in one flat view.

### Media Archive — hierarchical

Create a parent label, then children using `Parent/Child` naming. Nesting has
no depth limit:

```text
Media Archive
├── Media Archive/Tech
│   ├── Media Archive/Tech/Newsletters
│   └── Media Archive/Tech/Blogs
├── Media Archive/News
│   ├── Media Archive/News/Climate
│   └── Media Archive/News/Local
└── Media Archive/Entertainment
```

### Label incoming mail automatically

1. In Gmail, enter search criteria such as `from:newsletter@example.com`.
2. Open the search options and click "Create filter".
3. Check "Apply the label" and pick your label.
4. Optionally apply the filter to existing conversations.

## 5. First sign-in

Start the app and open <http://127.0.0.1:5000>. It redirects you to Google:

1. Sign in with the account that created the project.
2. Review the `gmail.modify` scope: read messages, change labels, and move
   messages to Trash. It cannot delete permanently.
3. Click "Continue". You land back on the app's home page.

The token is written to `token.json` and refreshed automatically. You only
sign in again if you delete that file, revoke access, or sign out.

## Account hardening

**Do not enrol this Google account in the Advanced Protection Program.** APP
blocks unverified third-party apps from Gmail data
([Google: Advanced Protection and apps][app-oauth]). This app is never
verified, and Google does not say whether a Personal-mode app is exempt, so
treat it as blocked until that is confirmed. Toggling APP around a token
refresh does not help: enrolment blocks access immediately.

Get most of APP's phishing protection without the blocking:

1. Register at least two hardware security keys or passkeys at
   [myaccount.google.com/security](https://myaccount.google.com/security). Two,
   so losing one does not lock you out.
2. Remove the weaker second factors — SMS and authenticator codes — so keys
   and passkeys are the only ones left.
3. Keep the recovery phone and email current and minimal. That is the residual
   attack surface APP would have closed.
4. Prune [myaccount.google.com/permissions](https://myaccount.google.com/permissions)
   from time to time.

## Troubleshooting

**`client_user_mismatch`** — you signed in with an account other than the one
that created the Personal-mode project. Sign in with the creating account;
no other account can use the app.

**`redirect_uri_mismatch`** — the client is a Desktop client, or the callback
URL is not in its authorized redirect URIs. The URI must match exactly,
including scheme, host, and port.

**"no client_secret_*.json" or "several client_secret_*.json"** — keep exactly
one downloaded client file in the project root.

## Keeping the credentials safe

- The `client_secret_*.json` file holds your OAuth client secret.
  `token.json` holds a refresh token that grants access to your mailbox.
  Never share either.
- Both are git-ignored, and `.gcloudignore` keeps them out of a source
  deploy. Never commit them.
- The deployed copies live in Secret Manager and a private GCS bucket, not in
  the image.

## Revoking access

1. Go to [Google Account permissions](https://myaccount.google.com/permissions).
2. Find the app and remove its access.

To use the app again, delete `token.json` and sign in.
