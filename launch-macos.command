#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3.11 -m venv .venv
fi
source .venv/bin/activate
export PYGAME_HIDE_SUPPORT_PROMPT=1
if [ ! -f .venv/instant-transmission-requirements ] || ! cmp -s requirements.txt .venv/instant-transmission-requirements; then
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  cp requirements.txt .venv/instant-transmission-requirements
fi
exec python run.py
