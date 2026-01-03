#!/bin/bash
# Gmail Read Later - Server Runner
# This script activates the Python environment and runs the Flask server

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"

# Try conda first, then venv
if command -v conda &> /dev/null; then
    # Initialize conda for this shell
    eval "$(conda shell.bash hook)"
    if conda env list | grep -q "gmail-app"; then
        conda activate gmail-app
    fi
elif [ -d "$APP_DIR/venv" ]; then
    source "$APP_DIR/venv/bin/activate"
fi

# Ensure logs directory exists
mkdir -p "$APP_DIR/logs"

# Run the Flask app
exec python "$APP_DIR/app.py"
