@echo off
cd /d "%~dp0"
title AirPulse - AI Demo & Tests

:menu
cls
echo ==========================================
echo        AirPulse - AI Simulation Menu
echo ==========================================
echo  1. Simulare NORMAL  (valori normale)
echo  2. Simulare ANOMALY (alerta imediata)
echo  3. Simulare RAMP    (crestere treptata)
echo  4. Ruleaza suita de teste (pytest)
echo  5. Iesire
echo ==========================================
set /p opt="Alege o optiune (1-5): "

if "%opt%"=="1" py -3.13 scripts\simulate_anomalies.py --mode normal
if "%opt%"=="2" py -3.13 scripts\simulate_anomalies.py --mode anomaly
if "%opt%"=="3" py -3.13 scripts\simulate_anomalies.py --mode ramp
if "%opt%"=="4" py -3.13 -m pytest -v
if "%opt%"=="5" exit /b

echo.
pause
goto menu