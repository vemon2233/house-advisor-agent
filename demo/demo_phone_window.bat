@echo off
rem HouseAdvisor demo phone window - entry point (logic in demo_phone_window.ps1)
echo Starting demo phone window...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0demo_phone_window.ps1" %*
