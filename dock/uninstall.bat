@echo off
setlocal EnableExtensions

title KALEKA Dock - Uninstaller
set "INSTALL_DIR=%LOCALAPPDATA%\KalekaDock"

echo Stopping KALEKA Dock...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*KalekaDock*main.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

echo Restoring Windows Taskbar...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Add-Type -MemberDefinition '[DllImport(\"user32.dll\")] public static extern IntPtr FindWindow(string cls, string title); [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr hWnd, int cmd);' -Name TB -Namespace Win; $h = [Win.TB]::FindWindow('Shell_TrayWnd', $null); if ($h -ne [IntPtr]::Zero) { [Win.TB]::ShowWindow($h, 5) | Out-Null }"

echo Removing Windows Auto-Start entry...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "KalekaDock" /f >nul 2>&1

echo Removing "%INSTALL_DIR%"...
if exist "%INSTALL_DIR%" (
    start "" /b cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q \"%INSTALL_DIR%\""
)

echo.
echo KALEKA Dock has been uninstalled and the Windows Taskbar restored.
pause
endlocal
