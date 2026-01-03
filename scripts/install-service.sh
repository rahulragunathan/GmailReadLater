#!/bin/bash
# Gmail Read Later - macOS Service Installer
# Installs and starts the launchd service

set -e

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_NAME="com.gmail-readlater.plist"
PLIST_SRC="$APP_DIR/scripts/$PLIST_NAME"
PLIST_DEST="$HOME/Library/LaunchAgents/$PLIST_NAME"
LOGS_DIR="$APP_DIR/logs"

echo "Gmail Read Later - Service Installer"
echo "====================================="
echo ""

# Create logs directory
mkdir -p "$LOGS_DIR"

# Make run script executable
chmod +x "$APP_DIR/scripts/run-server.sh"

# Stop existing service if running
if launchctl list | grep -q "com.gmail-readlater"; then
    echo "Stopping existing service..."
    launchctl unload "$PLIST_DEST" 2>/dev/null || true
fi

# Create plist with correct paths
echo "Installing service..."
sed "s|__APP_DIR__|$APP_DIR|g" "$PLIST_SRC" > "$PLIST_DEST"

# Load the service
echo "Starting service..."
launchctl load "$PLIST_DEST"

# Wait a moment for startup
sleep 2

# Check if running
if launchctl list | grep -q "com.gmail-readlater"; then
    echo ""
    echo "Service installed and running!"
    echo ""
    echo "The server will now:"
    echo "  - Start automatically on login"
    echo "  - Restart if it crashes"
    echo "  - Run in the background"
    echo ""
    echo "Open the app: http://127.0.0.1:5000"
    echo ""
    echo "View logs:"
    echo "  tail -f $LOGS_DIR/server.log"
    echo ""
    echo "Manage service:"
    echo "  Stop:    launchctl unload ~/Library/LaunchAgents/$PLIST_NAME"
    echo "  Start:   launchctl load ~/Library/LaunchAgents/$PLIST_NAME"
    echo "  Restart: ./scripts/install-service.sh"
    echo "  Remove:  ./scripts/uninstall-service.sh"
else
    echo ""
    echo "Warning: Service may not have started correctly."
    echo "Check logs: $LOGS_DIR/server.error.log"
    exit 1
fi
