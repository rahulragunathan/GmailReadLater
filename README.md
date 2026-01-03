# Gmail Read Later App

A local Python web application for browsing and managing your Gmail emails. Navigate through hierarchical label structures, manage "Read Later" emails, and perform bulk operations with an intuitive interface.

## Documentation

| Document | Description |
|----------|-------------|
| [Quick Start Guide](docs/QUICKSTART.md) | Get up and running in 5 minutes |
| [Gmail API Setup](docs/GMAIL_SETUP.md) | Detailed Gmail API configuration |
| [Architecture](docs/ARCHITECTURE.md) | System design and component overview |
| [Conda Setup](docs/CONDA_SETUP.md) | Conda environment management |
| [UI Mockups](docs/MOCKUPS.md) | Visual interface documentation |

## Features

### Navigation & Browsing
- **Hierarchical Media Archive navigation** - Browse through nested label structures with unlimited depth
- **Breadcrumb navigation** - Easy navigation through folder hierarchy
- **Dual browse modes** - Media Archive (hierarchical) or Read Later (flat list)
- **Random email picker** - Discover content by opening random emails

### Email Management
- **Visual read/unread indicators** - Unread emails shown with bold subjects and indicator dots
- **Auto-mark as read** - Emails automatically marked as read after 3 seconds when viewing
- **Toggle read/unread status** - Switch between read and unread states
- **Add/remove Read Later label** - Manage your reading list
- **Delete emails** - Move emails to trash

### Organization & Filtering
- **Sort emails** - By date, sender, or subject (ascending/descending)
- **Group by sender** - Collapsible sender groups (expanded by default)
- **Multi-select** - Select multiple emails with checkboxes
- **Bulk operations** - Mark read/unread, add/remove labels, or delete multiple emails at once

### Interface
- **Clean, modern design** - Google Material Design inspired
- **Fully responsive** - Works on desktop, tablet, and mobile
- **Fixed bottom action bar** - Easy access to bulk actions
- **Full HTML email rendering** - View emails as intended
- **Local and secure** - Runs on your machine with OAuth 2.0 authentication
- **PWA support** - Install as a standalone app on macOS, Windows, or mobile

## Prerequisites

- Python 3.13 (or Python 3.8+)
- A Google Account with Gmail
- Gmail labels organized hierarchically (optional for Media Archive)
- (Optional) Conda for environment management

## Gmail Label Structure

This app supports two browsing modes:

### 1. Media Archive (Hierarchical)
Organize emails in nested structures with unlimited depth:

```
Media Archive
├── Media Archive/Environment
│   ├── Media Archive/Environment/Inside Climate News
│   └── Media Archive/Environment/Grist
├── Media Archive/Things and People I Support
│   ├── Media Archive/Things and People I Support/Patreon
│   │   └── Media Archive/Things and People I Support/Patreon/Kate Beaton
│   └── Media Archive/Things and People I Support/Donors Choose
└── Media Archive/Tech
    ├── Media Archive/Tech/Newsletters
    └── Media Archive/Tech/Blog Updates
```

### 2. Read Later (Flat List)
A simple label for bookmarking emails to read later:

```
Read Later
```

## Installation

### 1. Clone or download this repository

```bash
cd GmailReadLaterApp
```

### 2. Create a virtual environment

**Option A: Using Conda (Recommended for Python 3.13)**
```bash
conda create -n gmail-app python=3.13
conda activate gmail-app
```

**Option B: Using venv**
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Set up Gmail API credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the Gmail API:
   - Go to "APIs & Services" > "Library"
   - Search for "Gmail API"
   - Click "Enable"
4. Create OAuth 2.0 credentials:
   - Go to "APIs & Services" > "Credentials"
   - Click "Create Credentials" > "OAuth client ID"
   - Choose "Desktop app" as the application type
   - Name it "Gmail Read Later App"
   - Click "Create"
5. Download the credentials:
   - Click the download button (⬇) next to your newly created OAuth 2.0 Client ID
   - Save the file as `credentials.json` in the project root directory

### 5. Create environment configuration

```bash
cp .env.example .env
```

Edit `.env` and update the values:

```
FLASK_SECRET_KEY=your-random-secret-key-here
FLASK_DEBUG=True
MEDIA_ARCHIVE_LABEL=Media Archive
READ_LATER_LABEL=Read Later
```

To generate a secure secret key:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

## Usage

### 1. Start the application

```bash
python app.py
```

### 2. First-time authentication

On first run, the app will:
1. Open your default web browser
2. Ask you to sign in to your Google Account
3. Request permission to access your Gmail
4. Save the authentication token locally (in `token.json`)

### 3. Browse your emails

Once authenticated, open your browser and navigate to:

```
http://127.0.0.1:5000
```

### Navigation Flow

#### Home Page
Choose your browsing mode:
- **Browse Media Archive** - Navigate through hierarchical folder structure
- **Browse Read Later** - View all emails marked to read later

#### Hierarchical Navigation (Media Archive)
- View breadcrumb trail showing your current location
- See sub-folders displayed first (with email counts)
- Browse emails at the current level below folders
- Click folders to navigate deeper
- Use sorting and grouping controls
- Enable multi-select for bulk operations

#### Email List View (Read Later or any label)
- **Sort** - By date, sender, or subject (click arrow to reverse order)
- **Group by Sender** - Organize emails into collapsible sender groups
- **Random** - Open a random email from the list
- **Select** - Enable checkboxes for multi-select mode
- **Select All / Deselect All** - Quick selection controls
- **Bulk Actions** (when emails selected):
  - Mark as Read / Mark as Unread
  - Add to Read Later / Remove from Read Later
  - Delete (move to trash)

#### Message View
- **Auto-mark as read** - After 3 seconds (unless already read)
- **Toggle Read/Unread** - Dynamic button based on current status
- **Toggle Read Later** - Add or remove Read Later label
- **Delete** - Move email to trash
- **View full HTML content** - Emails rendered with original styling

### Visual Indicators

- **Unread emails**: Bold subject line with blue indicator dot
- **Read emails**: Normal weight subject line with lighter text
- **Bulk action bar**: Appears at bottom when emails are selected

## Install as Desktop App (PWA)

The app can be installed as a Progressive Web App for a native-like experience.

### macOS / Windows / Linux

1. Start the Flask server: `python app.py`
2. Open `http://127.0.0.1:5000` in Chrome or Edge
3. Click the install icon in the address bar (or Menu → "Install Gmail Read Later")
4. The app will appear in your Dock/Start Menu as a standalone window

### Custom App Icon

To use a custom icon, create PNG files in `static/icons/`:

| File | Size | Purpose |
|------|------|---------|
| `icon-192.png` | 192x192 | Required for PWA install |
| `icon-512.png` | 512x512 | Required for PWA splash |
| `icon-180.png` | 180x180 | Apple touch icon |

Generate all sizes from a 512x512 source using ImageMagick:

```bash
brew install imagemagick  # macOS
for size in 72 96 128 144 152 180 192 384 512; do
    convert source-512.png -resize ${size}x${size} static/icons/icon-${size}.png
done
```

See `static/icons/ICONS_NEEDED.md` for complete icon requirements.

### Auto-Start Server (macOS)

Install as a background service so the server starts automatically on login:

```bash
./scripts/install-service.sh
```

This creates a launchd service that:
- Starts automatically on login
- Runs silently in the background
- Restarts if it crashes
- Logs to `logs/server.log`

**Service management:**
```bash
./scripts/status.sh              # Check if running
./scripts/uninstall-service.sh   # Remove service

# Or use launchctl directly:
launchctl unload ~/Library/LaunchAgents/com.gmail-readlater.plist  # Stop
launchctl load ~/Library/LaunchAgents/com.gmail-readlater.plist    # Start
```

## Project Structure

```
GmailReadLaterApp/
├── app.py                 # Flask application and routes
├── gmail_auth.py          # Gmail API authentication
├── gmail_manager.py       # Email fetching and management
├── config.py              # Configuration management
├── exceptions.py          # Custom exceptions
├── logger.py              # Logging setup
├── requirements.txt       # Python dependencies
├── .env                   # Environment configuration
├── .env.example           # Example environment config
├── credentials.json       # Gmail API credentials (you create this)
├── token.json             # OAuth token (auto-generated)
├── templates/
│   ├── base.html          # Base template
│   ├── index.html         # Home page (browse options)
│   ├── hierarchy.html     # Hierarchical navigation
│   ├── macros.html        # Reusable Jinja2 macros
│   ├── message.html       # Individual email view
│   └── error.html         # Error page
├── static/
│   ├── manifest.json      # PWA manifest
│   ├── css/
│   │   └── style.css      # Complete styling
│   ├── js/
│   │   └── message-management.js  # Frontend JavaScript
│   └── icons/             # PWA icons (you create these)
├── scripts/
│   ├── install-service.sh # Install macOS background service
│   ├── uninstall-service.sh
│   └── status.sh          # Check service status
├── logs/                   # Server logs (auto-created)
└── docs/
    ├── ARCHITECTURE.md    # System architecture
    ├── GMAIL_SETUP.md     # Gmail API setup guide
    ├── QUICKSTART.md      # Quick start guide
    ├── CONDA_SETUP.md     # Conda environment setup
    └── MOCKUPS.md         # UI mockups
```

## API Routes

### Page Routes
- `GET /` - Home page with browse options
- `GET /browse/<browse_type>` - Browse Media Archive or Read Later
- `GET /hierarchy/<label_path>` - Hierarchical label navigation
- `GET /label/<label_name>` - Email list with sorting/grouping
- `GET /message/<message_id>` - View individual email

### API Endpoints (Single Operations)
- `POST /api/mark-read/<message_id>` - Mark as read
- `POST /api/mark-unread/<message_id>` - Mark as unread
- `POST /api/add-read-later/<message_id>` - Add Read Later label
- `POST /api/remove-read-later/<message_id>` - Remove Read Later label
- `POST /api/delete/<message_id>` - Delete (trash) message
- `GET /api/message/<message_id>/status` - Get read/label status

### API Endpoints (Bulk Operations)
- `POST /api/bulk/mark-read` - Bulk mark as read
- `POST /api/bulk/mark-unread` - Bulk mark as unread
- `POST /api/bulk/add-label` - Bulk add label
- `POST /api/bulk/remove-label` - Bulk remove label
- `POST /api/bulk/delete` - Bulk delete (trash)

## Troubleshooting

### "credentials.json not found"
Make sure you've downloaded the OAuth credentials from Google Cloud Console and saved them as `credentials.json` in the project root.

### "No folders or emails found"
Ensure your Gmail labels match the configured label names in your `.env` file (`MEDIA_ARCHIVE_LABEL` and `READ_LATER_LABEL`).

### Port already in use
Change the port in your `.env` file:

```bash
PORT=8000
```

Or specify when running:

```bash
PORT=8000 python app.py
```

### Authentication issues
Delete `token.json` and restart the app to re-authenticate:

```bash
rm token.json
python app.py
```

### Bulk operations partially failing
The app shows a summary of succeeded/failed operations. Check your Gmail permissions and quota limits if operations are failing.

## Security Notes

- This app runs locally and doesn't send your data anywhere
- Your credentials and tokens are stored locally
- Never commit `credentials.json` or `token.json` to version control
- The `.gitignore` file is configured to exclude sensitive files
- OAuth 2.0 authentication ensures secure access to your Gmail

## Customization

### Change label names

Edit `.env`:

```
MEDIA_ARCHIVE_LABEL=My Archive
READ_LATER_LABEL=To Read
```

### Change the port

Edit `.env`:

```
PORT=8000
```

### Modify the UI

Edit the HTML templates in `templates/` and CSS in `static/css/style.css`.

### Adjust auto-mark delay

Edit `templates/message.html` and change the timeout value (default: 3000ms):

```javascript
setTimeout(async () => {
    await markAsRead(MESSAGE_ID);
    await loadMessageStatus();
}, 3000); // Change this value
```

## Advanced Features

### Label Caching
The app caches label information during each request to minimize Gmail API calls and improve performance.

### Hierarchical Label Detection
The app automatically detects label hierarchy based on the `/` delimiter in label names and calculates depth for proper organization.

### Smart Breadcrumbs
Breadcrumb navigation is automatically generated from the label path, allowing easy navigation back to any parent level.

### Responsive Design
The interface adapts to different screen sizes:
- **Desktop**: Multi-column grids, side-by-side controls
- **Tablet**: Reduced columns, stacked controls
- **Mobile**: Single column, full-width buttons

## Performance Tips

1. **Limit max results**: The app loads up to 100 emails per label by default
2. **Use label caching**: Labels are cached per request to reduce API calls
3. **Bulk operations**: Use bulk operations instead of individual actions for better performance
4. **Direct label access**: Bookmark specific label URLs for faster access

## License

This project is open source and available for personal use.
