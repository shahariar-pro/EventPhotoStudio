#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
    echo "=================================================="
    echo "  Event Photo Studio - First-Time macOS Setup"
    echo "=================================================="
    if ! command -v python3 >/dev/null 2>&1; then
        echo "[ERROR] Python 3 was not found."
        echo "Install it from https://www.python.org/downloads/macos/ (or: brew install python python-tk)"
        read -r -p "Press Enter to close..."
        exit 1
    fi
    echo "Creating virtual environment (.venv)..."
    python3 -m venv .venv
    echo "Installing dependencies..."
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/python app.py
