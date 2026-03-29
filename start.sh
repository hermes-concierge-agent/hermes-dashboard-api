#!/bin/bash
# Hermes Dashboard API - Start script
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Create venv if needed
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt -q
else
    source venv/bin/activate
fi

PORT=${PORT:-7821}
echo "Starting Hermes Dashboard API on port $PORT..."
exec python main.py
