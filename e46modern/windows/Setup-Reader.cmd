@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Native Windows preparation only. No driver setup, port discovery or vehicle I/O.
if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" (
    echo Use 64-bit Windows on Intel or AMD for this setup.
    exit /b 1
)
if not defined LOCALAPPDATA exit /b 1
set "base=%LOCALAPPDATA%\e46modern"
set "py=%base%\runtime\cpython-3.14.10-windows-x86_64-none\python.exe"
set "tools=%~dp0tools"
set "PYTHONHOME="
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
if exist "%py%" goto pythonready
if exist "%base%\runtime" (
    echo Existing runtime folder has no matching Python. Inspect it before continuing.
    exit /b 1
)
where.exe uv.exe >nul 2>nul || goto needuv
uv.exe --no-config python install --no-bin --no-registry --install-dir "%base%\runtime" 3.14.10
if errorlevel 1 exit /b 1

:pythonready
"%py%" -I -B -c "import sys; sys.exit(0 if sys.version_info[:3]==(3,14,10) else 1)"
if errorlevel 1 exit /b 1
if exist "%base%\pylib" goto checklib
where.exe uv.exe >nul 2>nul || goto needuv
uv.exe --no-config pip install --no-deps --only-binary :all: --require-hashes --python "%py%" --target "%base%\pylib" -r "%~dp0requirements.txt"
if errorlevel 1 exit /b 1

:checklib
set "PYTHONPATH=%base%\pylib"
"%py%" -I -B -c "import os,sys,pathlib; lib=pathlib.Path(os.environ['PYTHONPATH']); sys.path.insert(0,str(lib)); import serial,serial.tools.list_ports; sys.exit(0 if serial.VERSION=='3.5' and pathlib.Path(serial.__file__).resolve().is_relative_to(lib.resolve()) else 1)"
if errorlevel 1 (
    echo Could not validate pyserial 3.5. Existing libraries were left in place.
    exit /b 1
)
"%py%" -B "%tools%\e46_ms43.py" --help >nul
if errorlevel 1 exit /b 1
echo Windows reader ready. No serial port opened.
if not exist "%base%\sessions\*-e46_first_contact.json" (
    echo No local IDENT yet. See the reader guide for the first-contact checklist.
    exit /b 0
)
"%py%" -B "%tools%\e46_ms43.py" saved
exit /b %errorlevel%

:needuv
echo Install uv for Windows using the instructions in the project README, then reopen PowerShell.
exit /b 1
