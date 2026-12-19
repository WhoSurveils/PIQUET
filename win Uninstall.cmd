@echo off
rem Piquet's uninstaller for Windows. Double-click it.
setlocal
cd /d "%~dp0"
set "PYEXE="
for %%C in ("py -3" "python") do if not defined PYEXE for /f "delims=" %%P in ('%%~C -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else None" 2^>nul') do set "PYEXE=%%P"
if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PYEXE goto run
echo Python is not on this computer any more, so the uninstaller cannot run.
echo Delete Piquet's shortcuts from the desktop and the Start menu, then delete this folder:
echo %~dp0
pause
exit /b 1
:run
set "PYW=%PYEXE:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PYEXE%"
start "" "%PYW%" tools\installer.py --uninstall
endlocal
