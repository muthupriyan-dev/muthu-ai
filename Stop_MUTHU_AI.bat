@echo off
setlocal EnableExtensions
cd /d "%~dp0"
rem Closes the silent MUTHU AI (same as the quit hotkey). Only kills a pythonw.exe with the saved id.
if not exist "logs\silent.pid" goto :none
set /p PID=<"logs\silent.pid"
echo %PID%| findstr /R "^[0-9][0-9]*$" >nul
if errorlevel 1 goto :bad
taskkill /PID %PID% /FI "IMAGENAME eq pythonw.exe" /F >nul 2>nul
del "logs\silent.pid" >nul 2>nul
echo MUTHU AI closed. You can eject the pendrive now.
timeout /t 3 >nul
exit /b 0

:none
echo MUTHU AI is not running (logs\silent.pid not found).
timeout /t 3 >nul
exit /b 0

:bad
echo logs\silent.pid is damaged. Delete it and close pythonw.exe in Task Manager.
pause
exit /b 1
