#!/bin/bash
# Gmail Read Later - Server Runner
# This script activates the Python environment and runs the Flask server

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"

# Try conda first, then venv
if [ -f "/opt/anaconda3/etc/profile.d/conda.sh" ]; then
    # Source conda initialization script (required for non-interactive shells)
    source "/opt/anaconda3/etc/profile.d/conda.sh"
    conda activate GmailReadLaterApp
elif [ -f "$HOME/anaconda3/etc/profile.d/conda.sh" ]; then
    source "$HOME/anaconda3/etc/profile.d/conda.sh"
    conda activate GmailReadLaterApp
elif [ -f "$HOME/miniconda3/etc/profile.d/conda.sh" ]; then
    source "$HOME/miniconda3/etc/profile.d/conda.sh"
    conda activate GmailReadLaterApp
elif [ -d "$APP_DIR/venv" ]; then
    source "$APP_DIR/venv/bin/activate"
fi

# Ensure logs directory exists
mkdir -p "$APP_DIR/logs"

# Run the Flask app
exec python "$APP_DIR/app.py"
