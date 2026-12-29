@echo off
cd /d "%~dp0"
echo Starting WildlifeSafe from %CD%
echo Open http://127.0.0.1:8000/ after the server starts.
echo Press Ctrl+C to stop the server.
echo.
python -m uvicorn app:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
  echo.
  echo WildlifeSafe could not start. Check the error above.
  echo If dependencies are missing, run: python -m pip install -r requirements.txt
  pause
)
