@echo off
REM =====================================================================
REM  BUILD.bat
REM  Builds the Windows installers:
REM    installer_output\TranPoseStudio-Lite-Setup-1.1.0.exe   (free Lite)
REM
REM  Each installer bakes in ffmpeg + a default Whisper model, so once
REM  it's installed, the app needs NOTHING else: no Python, no ffmpeg,
REM  no pip packages, no internet.
REM
REM  The only thing you must install yourself is Python, 64-bit, version
REM  3.11 to 3.14. ffmpeg, the Whisper model and Inno Setup are
REM  downloaded the first time, so you need an internet connection.
REM
REM  Keep this file plain ASCII with CRLF line ends: cmd.exe misreads
REM  anything else.
REM =====================================================================
setlocal enableextensions
cd /d "%~dp0"
if not exist tools\build_deps.py goto :not_unzipped

echo === [1/6] Checking Python ===
REM 3.15 is too new: onnxruntime, which transcripts need, has no 3.15 version yet.
REM "win-amd64" rules out 32-bit and ARM Python, which some packages don't support.
REM Running the check also rules out the "python" that only opens the Microsoft Store.
set "PYCHECK=import sys, sysconfig, tkinter, venv; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 14) and sysconfig.get_platform() == 'win-amd64'))"
set "BASEPY="
REM Only look for a Python that is already here; don't let "py" install one.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
for %%P in ("python" "py -3.13" "py -3.14" "py -3.12" "py -3.11") do (
    if not defined BASEPY (
        %%~P -c "%PYCHECK%" >nul 2>nul <nul
        if not errorlevel 1 set "BASEPY=%%~P"
    )
)
if not defined BASEPY goto :no_python
%BASEPY% --version

echo === [2/6] Preparing ffmpeg ===
REM To use your own, put ffmpeg.exe and ffprobe.exe in the bin folder first.
%BASEPY% tools\build_deps.py ffmpeg
if errorlevel 1 goto :failed

echo === [3/6] Preparing Inno Setup ===
%BASEPY% tools\build_deps.py inno
if errorlevel 1 goto :failed

echo === [4/6] Installing the Python packages into .buildenv (this folder only) ===
REM Reuse .buildenv from an earlier run only if its Python is a usable one.
set "PY=%CD%\.buildenv\Scripts\python.exe"
set "NEWENV="
if not exist "%PY%" set "NEWENV=1"
if not defined NEWENV "%PY%" -c "%PYCHECK%" >nul 2>nul
if errorlevel 1 set "NEWENV=1"
if defined NEWENV %BASEPY% -m venv --clear .buildenv
if errorlevel 1 goto :failed
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :no_packages
"%PY%" -m pip install pyinstaller==6.22.3 -r requirements.txt
if errorlevel 1 goto :no_packages

echo === [5/6] Building TranPose Studio Lite (downloads the "base" model once, about 140 MB) ===
"%PY%" tools\build.py --edition lite
if errorlevel 1 goto :failed
if not exist "dist\Lite\TranPose Studio Lite\TranPose Studio Lite.exe" goto :failed

echo === [6/6] Making the Windows installer(s) ===
"%PY%" tools\build_deps.py installer Lite
if errorlevel 1 goto :failed
if not exist "installer_output\TranPoseStudio-Lite-Setup-1.1.0.exe" goto :failed

echo.
echo ================================================================
echo   SUCCESS
echo   Your Windows installer(s) are in installer_output\
echo     TranPoseStudio-Lite-Setup-1.1.0.exe
echo.
echo   Running an installer adds the app with a Start Menu shortcut,
echo   the user manual and a clean uninstaller. Nothing else needs to
echo   be installed: no Python, no ffmpeg, no internet.
echo ================================================================
pause
exit /b 0

:not_unzipped
echo.
echo   STOPPED: some files are missing. Unzip the whole folder first
echo   (right-click the zip, Extract All), then run BUILD.bat from there.
echo.
pause
exit /b 1

:no_python
echo.
echo   STOPPED: this build needs 64-bit Python, version 3.11 to 3.14.
echo   Python 3.15 is too new: some packages don't support it yet.
echo.
echo   Install Python 3.13 with this command, then run BUILD.bat again
echo   from a new window. It can sit next to the Python you have:
echo.
echo     winget install --id Python.Python.3.13 -e
echo.
echo   Or get it from https://www.python.org/downloads/windows/
echo   ("Windows installer (64-bit)").
echo.
pause
exit /b 1

:no_packages
echo.
echo   STOPPED: a Python package could not be installed. The error is
echo   above. Check your internet connection, then run BUILD.bat again.
echo.
pause
exit /b 1

:failed
echo.
echo   STOPPED: the build did not finish. The error is just above.
echo.
pause
exit /b 1
