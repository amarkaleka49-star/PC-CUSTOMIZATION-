@echo off
setlocal EnableExtensions

title KALEKA macOS Menu Bar - Uninstaller
set "INSTALL_DIR=%LOCALAPPDATA%\KalekaMenuBar"

echo Stopping KALEKA Menu Bar...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*KalekaMenuBar*main.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Removing Windows Auto-Start entry...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "KalekaMenuBar" /f >nul 2>&1

echo Removing "%INSTALL_DIR%"...
if exist "%INSTALL_DIR%" (
    start "" /b cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q \"%INSTALL_DIR%\""
)

echo.
echo KALEKA macOS Menu Bar has been uninstalled.
pause
endlocal
