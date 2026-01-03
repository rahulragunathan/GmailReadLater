#!/bin/bash
# Gmail Read Later - macOS Service Uninstaller
# Stops and removes the launchd service

PLIST_NAME="com.gmail-readlater.plist"
PLIST_DEST="$HOME/Library/LaunchAgents/$PLIST_NAME"

echo "Gmail Read Later - Service Uninstaller"
echo "======================================="
echo ""

if [ -f "$PLIST_DEST" ]; then
    echo "Stopping service..."
    launchctl unload "$PLIST_DEST" 2>/dev/null || true

    echo "Removing service..."
    rm -f "$PLIST_DEST"

    echo ""
    echo "Service removed successfully."
    echo "The server will no longer start automatically."
else
    echo "Service not installed."
fi
