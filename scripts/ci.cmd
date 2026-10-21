@echo off
setlocal
wsl.exe -d Ubuntu -u lw --cd "%~dp0.." --exec python3 ci/install-tools.py
if errorlevel 1 exit /b %ERRORLEVEL%
wsl.exe -d Ubuntu -u lw --cd "%~dp0.." --exec python3 ci/run.py %*
exit /b %ERRORLEVEL%
