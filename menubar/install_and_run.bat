@echo off
setlocal EnableExtensions

title KALEKA macOS Menu Bar - Installer
color 0B

set "SRC_DIR=%~dp0"
set "INSTALL_DIR=%LOCALAPPDATA%\KalekaMenuBar"

echo ============================================================
echo   KALEKA macOS Frosted Dark Menu Bar - Installer
echo ============================================================
echo.
echo Permanent install folder: "%INSTALL_DIR%"
echo (After installation, you can safely delete this Desktop folder.)
echo.

:: Locate Python 3
set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=py -3"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python 3 was not found on PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo and check "Add Python to PATH", then run this installer again.
    pause
    exit /b 1
)

echo [1/5] Stopping any running KALEKA Menu Bar instance...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*KalekaMenuBar*main.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo [2/5] Copying application files to "%INSTALL_DIR%"...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
if not exist "%INSTALL_DIR%\app" mkdir "%INSTALL_DIR%\app"

xcopy "%SRC_DIR%app\*" "%INSTALL_DIR%\app\" /E /I /Y /Q >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy application files.
    pause
    exit /b 1
)
copy /Y "%SRC_DIR%requirements.txt" "%INSTALL_DIR%\requirements.txt" >nul
copy /Y "%SRC_DIR%settings.json" "%INSTALL_DIR%\settings.json" >nul
copy /Y "%SRC_DIR%uninstall.bat" "%INSTALL_DIR%\uninstall.bat" >nul
copy /Y "%SRC_DIR%README.txt" "%INSTALL_DIR%\README.txt" >nul

echo [3/5] Setting up isolated Python environment and installing requirements...
if not exist "%INSTALL_DIR%\venv\Scripts\python.exe" (
    %PY_CMD% -m venv "%INSTALL_DIR%\venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create Python virtual environment.
        pause
        exit /b 1
    )
)

"%INSTALL_DIR%\venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
"%INSTALL_DIR%\venv\Scripts\python.exe" -m pip install -r "%INSTALL_DIR%\requirements.txt"
if errorlevel 1 (
    echo [ERROR] Failed to install required Python packages.
    echo Please check your internet connection and try again.
    pause
    exit /b 1
)

echo [4/5] Enabling automatic start with Windows...
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "KalekaMenuBar" /t REG_SZ /d "\"%INSTALL_DIR%\venv\Scripts\pythonw.exe\" \"%INSTALL_DIR%\app\main.py\"" /f >nul
if errorlevel 1 (
    echo [WARNING] Could not write Windows Startup registry entry.
)

echo [5/5] Launching KALEKA macOS Menu Bar...
start "" "%INSTALL_DIR%\venv\Scripts\pythonw.exe" "%INSTALL_DIR%\app\main.py"

echo.
echo ============================================================
echo   DONE! KALEKA Menu Bar is now running.
echo ============================================================
echo.
echo - Move your mouse to the top edge of the screen to show it (75 ms).
echo - Move your mouse away from the bar to hide it (25 ms).
echo - Press Alt+Space anytime for Spotlight Search.
echo - Click "KALEKA" in the center to customize settings.
echo - You may now safely DELETE this "menubar" folder from Desktop.
echo - To uninstall later, run: "%INSTALL_DIR%\uninstall.bat"
echo.
pause
endlocal
