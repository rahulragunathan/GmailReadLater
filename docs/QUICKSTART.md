# Quick Start Guide

Get your Gmail Read Later App running in 5 minutes!

## Prerequisites Checklist

- [ ] Python 3.8 or higher installed
- [ ] Gmail account
- [ ] Google Cloud project created (see [GMAIL_SETUP.md](GMAIL_SETUP.md))

## Setup Steps

### 1. Install Dependencies

```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Get Gmail API Credentials

Follow the detailed guide in [GMAIL_SETUP.md](GMAIL_SETUP.md) to:
1. Create a Google Cloud project
2. Enable Gmail API
3. Download `credentials.json` to this directory

### 3. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` and set your secret key:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Copy the output and paste it as `FLASK_SECRET_KEY` in `.env`.

### 4. Set Up Gmail Labels (Optional)

The app supports two browsing modes. Create labels as needed:

**Read Later** (flat label for bookmarking):
```
Read Later
```
Simply create a label called "Read Later" and apply it to emails you want to read later.

**Media Archive** (hierarchical browsing - optional):
```
Media Archive
├── Media Archive/Tech
│   └── Media Archive/Tech/Newsletters
├── Media Archive/News
└── Media Archive/Personal
```
Create nested labels for organized hierarchical browsing.

### 5. Start the App

**Option A: Use the start script**
```bash
./start.sh
```

**Option B: Manual start**
```bash
python app.py
```

### 6. First-Time Authentication

1. Browser opens automatically
2. Sign in to Google
3. Click "Advanced" → "Go to Gmail Read Later App (unsafe)"
4. Click "Continue" to grant permissions
5. Close the browser tab
6. Return to http://127.0.0.1:5000

## Verify It's Working

You should see:
- Home page with two browse options (Media Archive and Read Later)
- Click "Browse Read Later" to see emails with that label
- Click an email to view it
- Action buttons work (Mark as Read/Unread, Read Later toggle, Delete)

## Troubleshooting

**No emails showing?**
- Ensure you have a "Read Later" or "Media Archive" label in Gmail
- Apply these labels to some emails
- Check the label names match your `.env` configuration

**Can't authenticate?**
- Delete `token.json` and try again
- Check `credentials.json` is in the right place
- Verify you added your email as a test user in Google Cloud

**Port 5000 already in use?**
```bash
PORT=8000 python app.py
```

## Next Steps

- Read [README.md](../README.md) for full documentation
- Check [MOCKUPS.md](MOCKUPS.md) to see what the UI looks like
- Review [ARCHITECTURE.md](ARCHITECTURE.md) to understand the system design
- Customize the app by editing templates and CSS

## Daily Usage

Once set up, just run:

```bash
./start.sh
```

Or:

```bash
source venv/bin/activate
python app.py
```

Open http://127.0.0.1:5000 and start reading!

## Optional: Install as Desktop App

Install as a PWA for a native app experience:

1. Open `http://127.0.0.1:5000` in Chrome or Edge
2. Click the install icon in the address bar (⊕) or Menu → "Install Gmail Read Later"
3. The app appears in your Dock/Start Menu

To add a custom icon, see the PWA section in [README.md](../README.md#install-as-desktop-app-pwa).
