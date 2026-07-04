#!/bin/bash

# Gmail Read Later App - Start Script

set -e
cd "$(dirname "$0")"

echo "Starting Gmail Read Later App..."

# Activate the virtual environment, creating it if needed
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment (.venv)..."
    python3 -m venv .venv
fi
source .venv/bin/activate

# Install/update dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

# Check for credentials.json
if [ ! -f "credentials.json" ]; then
    echo ""
    echo "ERROR: credentials.json not found!"
    echo "Please follow the setup instructions in docs/GMAIL_SETUP.md"
    echo ""
    exit 1
fi

# Check for .env file
if [ ! -f ".env" ]; then
    echo "Creating .env file from template..."
    cp .env.example .env
    echo "Please edit .env file with your configuration"
fi

# Start the app
echo ""
echo "Starting Flask application..."
echo "Open your browser to: http://127.0.0.1:5000"
echo ""
python app.py
