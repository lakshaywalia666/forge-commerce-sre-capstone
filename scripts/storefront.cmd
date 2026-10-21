@echo off
setlocal
set "forge_node=node"
where node >nul 2>nul
if errorlevel 1 set "forge_node=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"
"%forge_node%" "%~dp0storefront.mjs" %*
exit /b %ERRORLEVEL%
