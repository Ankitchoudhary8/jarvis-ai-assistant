@echo off
rem Native host owns the background voice service.
call "%~dp0Start-Jarvis.cmd" -NoBrowser
exit /b %errorlevel%
