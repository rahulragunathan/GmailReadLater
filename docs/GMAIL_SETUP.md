# Gmail API Setup Guide

This guide walks you through setting up Gmail API credentials for the Gmail Read Later App.

## Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Sign in with your Google Account
3. Click "Select a project" at the top
4. Click "New Project"
5. Enter a project name (e.g., "Gmail Read Later")
6. Click "Create"

## Step 2: Enable Gmail API

1. Make sure your new project is selected
2. In the left sidebar, click "APIs & Services" > "Library"
3. Search for "Gmail API"
4. Click on "Gmail API" in the results
5. Click the "Enable" button

## Step 3: Configure OAuth Consent Screen

1. Go to "APIs & Services" > "OAuth consent screen"
2. Select "External" as the user type
3. Click "Create"
4. Fill in the required fields:
   - **App name**: Gmail Read Later App
   - **User support email**: Your email address
   - **Developer contact email**: Your email address
5. Click "Save and Continue"
6. On the "Scopes" page, click "Save and Continue" (we'll add scopes in code)
7. On the "Test users" page, add your Gmail address
8. Click "Save and Continue"
9. Review and click "Back to Dashboard"

## Step 4: Create OAuth 2.0 Credentials

1. Go to "APIs & Services" > "Credentials"
2. Click "Create Credentials" at the top
3. Select "OAuth client ID"
4. Choose "Desktop app" as the Application type
5. Name it "Gmail Read Later Desktop Client"
6. Click "Create"
7. A dialog will show your credentials - click "OK"

## Step 5: Download Credentials

1. In the "Credentials" page, find your newly created OAuth 2.0 Client ID
2. Click the download icon (⬇) on the right side
3. Save the file as `credentials.json`
4. Move `credentials.json` to your project root directory:
   ```
   GmailReadLaterApp/credentials.json
   ```

## Step 6: Set Up Gmail Labels

The app supports two browsing modes. Set up labels based on how you want to use it:

### Option A: Read Later (Simple Bookmarking)

Create a single label for bookmarking emails:

1. Open Gmail
2. In the left sidebar, scroll down and click "Create new label"
3. Name it "Read Later"
4. Click "Create"

Apply this label to any email you want to read later. The app shows all emails with this label in a flat list.

### Option B: Media Archive (Hierarchical Organization)

Create a nested label structure for organized browsing:

1. Create the parent label "Media Archive"
2. Create child labels using the format "Media Archive/Category"
3. Create deeper levels like "Media Archive/Category/Subcategory"

Example structure:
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

### Applying labels automatically:

Set up Gmail filters to automatically label incoming emails:

1. In Gmail, click the search box and enter criteria (e.g., `from:newsletter@example.com`)
2. Click the down arrow in the search box
3. Click "Create filter"
4. Check "Apply the label" and select your label
5. Optionally check "Also apply filter to matching conversations"
6. Click "Create filter"

## Step 7: First Run

When you first run the app:

```bash
python app.py
```

1. Your browser will automatically open
2. Sign in to your Google Account
3. You'll see a warning "Google hasn't verified this app"
   - Click "Advanced"
   - Click "Go to Gmail Read Later App (unsafe)"
   - This warning appears because the app is in testing mode and only for your personal use
4. Review the permissions:
   - The app requests `gmail.modify` scope which allows reading emails, modifying labels, and moving emails to trash
5. Click "Continue"
6. You should see "The authentication flow has completed"
7. Close the browser tab and return to the app

The app will create a `token.json` file that stores your authentication. You won't need to sign in again unless you delete this file.

## Troubleshooting

### "Access blocked: This app's request is invalid"

Your OAuth consent screen might not be configured correctly. Make sure you:
- Added your email as a test user
- Selected "External" user type
- Filled in all required fields

### "The app is in testing mode"

This is normal for personal projects. You can:
- Keep it in testing mode (works fine for personal use)
- Or publish the app (not necessary unless sharing with others)

### "redirect_uri_mismatch"

Make sure you selected "Desktop app" as the application type, not "Web application".

## Security Best Practices

1. **Never share your `credentials.json` file** - It contains your OAuth client secret
2. **Never share your `token.json` file** - It contains your access token
3. **Never commit these files to Git** - They're already in `.gitignore`
4. **Only use this on your personal computer** - Don't deploy to a server
5. **Keep your app in testing mode** - No need to verify for personal use

## Revoking Access

If you want to revoke the app's access to your Gmail:

1. Go to [Google Account Security](https://myaccount.google.com/security)
2. Scroll to "Third-party apps with account access"
3. Find "Gmail Read Later App"
4. Click "Remove Access"

To use the app again, delete `token.json` and re-authenticate.
