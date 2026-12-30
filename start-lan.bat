@echo off
setlocal
cd /d "%~dp0"
echo Enter the IPv4 address of THIS server laptop from ipconfig.
set /p "WS_LAN_IP=Server IPv4 address: "
if not defined WS_LAN_IP exit /b 1
python setup_lan.py "%WS_LAN_IP%"
if errorlevel 1 exit /b 1
echo.
echo On each laptop, trust data\lan-tls\ca.cer as described in README.md.
echo Open https://%WS_LAN_IP%:8443/
call start-https.bat "data\lan-tls\server.pem" "data\lan-tls\server-key.pem"
endlocal
