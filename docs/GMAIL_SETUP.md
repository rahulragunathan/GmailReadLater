# Gmail API Setup

How to create the Google Cloud project, OAuth client, and Gmail labels the
app needs.

## 1. Create a Google Cloud project

1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Click "Select a project" → "New Project".
3. Name it, for example "Gmail Read Later", and click "Create".

## 2. Enable the Gmail API

1. Select the project.
2. APIs & Services → Library.
3. Search for "Gmail API", open it, and click "Enable".

## 3. Configure the OAuth consent screen

1. APIs & Services → OAuth consent screen.
2. Choose **External** as the user type and click "Create".
3. Fill in the app name, your support email, and your developer contact
   email.
4. Leave the Scopes page empty. The app requests its scope in code.
5. Add your own Gmail address as a test user.
6. Save and return to the dashboard.

**Publish the consent screen to production.** Click "Publish app". The app
stays unverified, which is fine for personal use, but publishing changes how
long the refresh token lives:

| Consent screen state | Refresh token |
|----------------------|---------------|
| Testing | Expires after 7 days, forcing a weekly re-login |
| In production | Does not expire on a schedule |

A refresh token is still revoked by an account password change, six months of
disuse, manual revocation at
[myaccount.google.com/permissions](https://myaccount.google.com/permissions),
or enrolling in Advanced Protection.

## 4. Create the OAuth client

The app uses the **web** OAuth flow with a redirect URI, so the client must be
a **Web application** client. A Desktop client cannot register an `https://`
redirect URI and produces `redirect_uri_mismatch`.

1. APIs & Services → Credentials.
2. Create Credentials → OAuth client ID → **Web application**.
3. Name it, for example "Gmail Read Later (web)".
4. Add these authorized redirect URIs:
   - `http://localhost:5000/oauth2callback`
   - `http://127.0.0.1:5000/oauth2callback`
   - the deployed URL plus `/oauth2callback`, once it exists — see
     [CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md)
5. Click "Create", then download the JSON.
6. Save it as `credentials.json` in the project root.

Tokens are per-client. If you replace the client, delete `token.json` and
sign in again; the old token cannot be refreshed by the new client.

## 5. Create the Gmail labels

The app reads two label trees, named by `MEDIA_ARCHIVE_LABEL` and
`READ_LATER_LABEL` in `.env`.

### Read Later — flat bookmarking

In Gmail's sidebar, click "Create new label" and name it "Read Later". Apply
it to anything you want to come back to. The app lists these in one flat view.

### Media Archive — hierarchical

Create a parent label, then children using `Parent/Child` naming. Nesting has
no depth limit:

```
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

## 6. First sign-in

Start the app and open <http://127.0.0.1:5000>. It redirects you to Google:

1. Sign in to your Google account.
2. Google warns that the app is not verified. Click **Advanced** → **Go to
   Gmail Read Later App (unsafe)**.
3. Review the `gmail.modify` scope: read messages, change labels, and move
   messages to Trash. It cannot delete permanently.
4. Click "Continue". You land back on the app's home page.

The token is written to `token.json` and refreshed automatically. You only
sign in again if you delete that file, revoke access, or sign out.

## Account hardening

**Do not enrol this Google account in the Advanced Protection Program.** APP
blocks every unverified third-party OAuth app from Gmail scopes, including
this one, in every environment. Hosting on Cloud Run does not change the
client's unverified status, and toggling APP around a token refresh does not
help: enrolment blocks access immediately, so the app is broken for as long as
APP is on.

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

**"Access blocked: This app's request is invalid"** — the consent screen is
incomplete. Check that the user type is External, every required field is
filled, and your address is a test user (or the app is published).

**`redirect_uri_mismatch`** — the client is a Desktop client, or the callback
URL is not in its authorized redirect URIs. The URI must match exactly,
including scheme, host, and port.

**Weekly re-login** — the consent screen is still in Testing. Publish it to
production (step 3).

## Keeping the credentials safe

- `credentials.json` holds your OAuth client secret. `token.json` holds a
  refresh token that grants access to your mailbox. Never share either.
- Both are git-ignored. Never commit them.
- The deployed copies live in Secret Manager and a private GCS bucket, not in
  the image. See [CLOUD_RUN_DEPLOYMENT.md](CLOUD_RUN_DEPLOYMENT.md).

## Revoking access

1. Go to [Google Account permissions](https://myaccount.google.com/permissions).
2. Find the app and remove its access.

To use the app again, delete `token.json` and sign in.
