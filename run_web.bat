@echo off
cd /d %~dp0
python -m pip install -r requirements.txt
set WEB_FAST_MODE=1
python -m uvicorn app:app --host 0.0.0.0 --port 8000
pause
