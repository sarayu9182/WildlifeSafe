@echo off
setlocal
cd /d "%~dp0"
if "%~2"=="" (
  echo Usage: start-https.bat "certificate.pem" "private-key.pem"
  exit /b 1
)
if not exist "%~1" (
  echo Certificate file not found.
  exit /b 1
)
if not exist "%~2" (
  echo Private key file not found.
  exit /b 1
)
set WS_HTTPS=1
echo Starting HTTPS on the network. Use a trusted certificate for the server hostname.
python -m uvicorn app:app --host 0.0.0.0 --port 8443 --ssl-certfile "%~1" --ssl-keyfile "%~2"
endlocal
