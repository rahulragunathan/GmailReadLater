#!/bin/bash

# Gmail Read Later App - Start Script

echo "Starting Gmail Read Later App..."

# Check if we're in a conda environment
if [ -n "$CONDA_DEFAULT_ENV" ]; then
    echo "Using conda environment: $CONDA_DEFAULT_ENV"
# Check if virtual environment exists
elif [ -d "venv" ]; then
    echo "Activating virtual environment..."
    source venv/bin/activate
else
    echo "No virtual environment found!"
    echo "Please create one using either:"
    echo "  - conda create -n gmail-app python=3.13 && conda activate gmail-app"
    echo "  - python3 -m venv venv && source venv/bin/activate"
    exit 1
fi

# Install/update dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

# Check for credentials.json
if [ ! -f "credentials.json" ]; then
    echo ""
    echo "ERROR: credentials.json not found!"
    echo "Please follow the setup instructions in GMAIL_SETUP.md"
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
