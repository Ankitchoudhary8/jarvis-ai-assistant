@echo off
title JARVIS V12.1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Start-Jarvis.ps1" %*
exit /b %errorlevel%
