@echo off
setlocal EnableExtensions

title KALEKA macOS Dock - Installer
color 0B

set "SRC_DIR=%~dp0"
set "INSTALL_DIR=%LOCALAPPDATA%\KalekaDock"

echo ============================================================
echo   KALEKA macOS Dock - Installer
echo ============================================================
echo.
echo Permanent install folder: "%INSTALL_DIR%"
echo (After installation, you can safely delete this Desktop folder.)
echo.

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
    pause
    exit /b 1
)

echo [1/5] Stopping any running KALEKA Dock instance...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*KalekaDock*main.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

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
if not exist "%INSTALL_DIR%\settings.json" (
    copy /Y "%SRC_DIR%settings.json" "%INSTALL_DIR%\settings.json" >nul
)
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
    pause
    exit /b 1
)

echo [4/5] Enabling automatic start with Windows...
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "KalekaDock" /t REG_SZ /d "\"%INSTALL_DIR%\venv\Scripts\pythonw.exe\" \"%INSTALL_DIR%\app\main.py\"" /f >nul

echo [5/5] Launching KALEKA macOS Dock...
start "" "%INSTALL_DIR%\venv\Scripts\pythonw.exe" "%INSTALL_DIR%\app\main.py"

echo.
echo ============================================================
echo   DONE! KALEKA macOS Dock is now running.
echo ============================================================
echo.
echo - Move your mouse to the bottom edge of the screen to reveal the Dock.
echo - Drag and drop apps or shortcuts onto the Dock to add them.
echo - Right-click any icon or the Dock shelf for Dock Options.
echo - You may now safely DELETE this "dock" folder from Desktop.
echo.
pause
endlocal
