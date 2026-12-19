@echo off
rem Piquet's installer for Windows. Double-click it.
setlocal
cd /d "%~dp0"
set "PYEXE="
for %%C in ("py -3" "python") do if not defined PYEXE for /f "delims=" %%P in ('%%~C -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else None" 2^>nul') do set "PYEXE=%%P"
if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PYEXE goto run
echo Piquet needs Python 3.10 or newer.
where winget >nul 2>&1 || (echo Install Python from https://www.python.org/downloads/ then double-click win Install again. & pause & exit /b 1)
choice /m "Install Python 3.12 and Git now with winget"
if errorlevel 2 exit /b 1
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYEXE (echo Python was installed. Sign out and in, then double-click win Install again. & pause & exit /b 1)
:run
set "PYW=%PYEXE:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PYEXE%"
start "" "%PYW%" tools\installer.py
endlocal
