@echo off
setlocal
if "%~1"=="" goto tunnel
if "%~1"=="tunnel" goto tunnel
if "%~1"=="ssh" goto connect
if "%~1"=="status" goto status
if "%~1"=="monitor" goto monitor
echo Usage: scripts\mac.cmd [tunnel^|monitor^|ssh^|status]
exit /b 1
:tunnel
echo Keep this terminal open. Forge on the Mac: http://127.0.0.1:8081
echo If port 8081 is occupied, stop your local commerce launcher first.
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8081:127.0.0.1:8081 forge-mac
exit /b %ERRORLEVEL%
:monitor
echo Keep this terminal open. Grafana: http://127.0.0.1:3000/d/forge-runtime
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=20 -L 127.0.0.1:3000:127.0.0.1:3000 -L 127.0.0.1:9090:127.0.0.1:9090 -L 127.0.0.1:3200:127.0.0.1:3200 forge-mac
exit /b %ERRORLEVEL%
:connect
ssh forge-mac
exit /b %ERRORLEVEL%
:status
ssh forge-mac "if test -f /etc/forge/containers/settings.json; then /opt/forge/bin/container-stack status; else systemctl --no-pager status forge-commerce postgresql@18-main; fi"
exit /b %ERRORLEVEL%
