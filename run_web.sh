#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
export WEB_FAST_MODE=1
python3 -m uvicorn app:app --host 0.0.0.0 --port 8000
