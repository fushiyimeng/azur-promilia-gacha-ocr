@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\vc_redist.x64.exe" goto launch
reg query "HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" /v Installed /reg:64 2>nul | findstr /i /c:"0x1" >nul
if not errorlevel 1 goto launch
echo Installing the bundled Microsoft Visual C++ x64 runtime...
start "" /wait "%~dp0runtime\vc_redist.x64.exe" /install /passive /norestart
set "vcstatus=%errorlevel%"
if "%vcstatus%"=="0" goto launch
if "%vcstatus%"=="1638" goto launch
if "%vcstatus%"=="3010" (
    echo Windows needs a restart before starting the app. Restart and run Start.cmd again.
) else (
    echo Visual C++ setup returned %vcstatus%. Run runtime\vc_redist.x64.exe manually, then retry.
)
pause
exit /b %vcstatus%
:launch
start "" "%~dp0GachaDesktop.exe"
