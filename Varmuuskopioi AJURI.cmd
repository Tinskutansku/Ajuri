@echo off
title AJURI varmuuskopio
cd /d "%~dp0"
venv\Scripts\python.exe scripts\varmuuskopio.py ota %*
pause
