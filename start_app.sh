#!/bin/bash

# Gmail Read Later App - Start Script
#
# Runs the local dev server against whatever Python environment is active.
# Create and activate one first — see the Installation section of README.md.

set -e
cd "$(dirname "$0")"

echo "Starting Gmail Read Later App..."

if [ ! -f "credentials.json" ]; then
    echo ""
    echo "ERROR: credentials.json not found."
    echo "Follow the setup instructions in docs/GMAIL_SETUP.md"
    echo ""
    exit 1
fi

if [ ! -f ".env" ]; then
    echo "Creating .env from .env.example..."
    cp .env.example .env
    echo "Edit .env and set FLASK_SECRET_KEY before continuing."
    exit 1
fi

echo ""
echo "Open your browser to: http://127.0.0.1:5000"
echo ""
python app.py
