@echo off
cd /d "%~dp0"
title AirPulse - Start Services

echo Pornire containere AirPulse (FastAPI, Prometheus, Grafana)...
docker compose up -d

echo Asteptare 5 secunde pentru initializarea serviciilor...
timeout /t 5 /nobreak >nul

echo Deschidere Grafana in browser...
start http://localhost:3000

echo Sistemul AirPulse este pornit!
pause