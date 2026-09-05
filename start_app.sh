#!/bin/bash

# Gmail Read Later App - Start Script
#
# Runs the local dev server. It never creates a virtual environment: the
# environment lives outside the repository at ~/Python-Envs/<project>, with
# .venv here as a symlink to it. A real .venv directory inside a cloud-synced
# folder causes constant sync churn, so this script fails instead of making
# one. Create it with: standardize-python-envs.sh new

set -e
cd "$(dirname "$0")"

echo "Starting Gmail Read Later App..."

if [ ! -e ".venv" ]; then
    echo ""
    echo "ERROR: .venv not found."
    echo "Create the environment with:  standardize-python-envs.sh new"
    echo "then install dependencies with:"
    echo "  uv pip install --python .venv/bin/python -r requirements.txt"
    echo ""
    exit 1
fi

if [ ! -L ".venv" ]; then
    echo ""
    echo "ERROR: .venv is a real directory, not a symlink."
    echo "Relocate it with:  standardize-python-envs.sh envs"
    echo ""
    exit 1
fi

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
.venv/bin/python app.py
