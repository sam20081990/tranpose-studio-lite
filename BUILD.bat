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
REM  Run this ONCE, on Windows, with an internet connection. The build
REM  machine needs Python (a normal dev tool) — the finished installer
REM  does not.
REM =====================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM --- Capture these into plain variable names up front. -----------------
REM %ProgramFiles(x86)% contains a literal ")" — referencing it directly
REM inside any "if ... ( ... )" block confuses cmd.exe's parenthesis
REM matching and silently breaks that whole block. Capturing it here,
REM before any block, and using %PF86% everywhere else avoids that trap
REM entirely. (This was the actual bug that made step 6 below fail
REM silently in the previous version of this script.)
set "PF86=%ProgramFiles(x86)%"
set "PF64=%ProgramFiles%"

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo Python was not found on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    echo ^(tick "Add python.exe to PATH" during install^) then re-run this script.
    echo.
    pause
    exit /b 1
)

echo === [1/6] Creating an isolated build environment ===
python -m venv .buildenv
call .buildenv\Scripts\activate.bat

echo === [2/6] Installing build dependencies (one-time, build machine only) ===
python -m pip install --upgrade pip >nul
pip install pyinstaller faster-whisper tkinterdnd2 huggingface_hub

echo === [3/6] Preparing ffmpeg ===
if not exist bin mkdir bin

REM Already have ffmpeg.exe + ffprobe.exe sitting in bin\? Use those and
REM skip downloading entirely — this is the drop-in spot: put your own
REM ffmpeg.exe and ffprobe.exe in the "bin" folder next to this script
REM before running it, and this step becomes a no-op.
set "HAVE_FFMPEG="
if exist "bin\ffmpeg.exe" if exist "bin\ffprobe.exe" set "HAVE_FFMPEG=1"

if defined HAVE_FFMPEG (
    echo Found existing bin\ffmpeg.exe and bin\ffprobe.exe — using those, skipping download.
) else (
    echo No ffmpeg found in bin\ — downloading a static build...
    if not exist ffmpeg_dl.zip (
        curl -L -o ffmpeg_dl.zip https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
    )
    if not exist ffmpeg_extract (
        powershell -NoProfile -Command "Expand-Archive -Force 'ffmpeg_dl.zip' 'ffmpeg_extract'"
    )
    for /f "delims=" %%i in ('dir /b /s ffmpeg_extract\ffmpeg.exe') do copy /y "%%i" bin\ffmpeg.exe >nul
    for /f "delims=" %%i in ('dir /b /s ffmpeg_extract\ffprobe.exe') do copy /y "%%i" bin\ffprobe.exe >nul
)

if not exist bin\ffmpeg.exe (
    echo.
    echo Could not find or download ffmpeg.
    echo Either place your own ffmpeg.exe + ffprobe.exe into the "bin" folder
    echo next to this script, or download a "release essentials" build from
    echo https://www.gyan.dev/ffmpeg/builds/ and put ffmpeg.exe + ffprobe.exe
    echo there yourself, then re-run.
    pause
    exit /b 1
)

REM ffmpeg's own licence ships inside both apps (docs\LICENSES).
if not exist docs\LICENSES mkdir docs\LICENSES
if exist ffmpeg_extract (
    for /f "delims=" %%i in ('dir /b /s ffmpeg_extract\LICENSE*') do copy /y "%%i" docs\LICENSES\FFmpeg-LICENSE.txt >nul
)
if not exist docs\LICENSES\FFmpeg-LICENSE.txt (
    echo NOTE: ffmpeg's LICENSE file wasn't found. If you supplied your own ffmpeg,
    echo       copy its licence to docs\LICENSES\FFmpeg-LICENSE.txt before selling.
)

echo === [4/6] Building TranPose Studio Lite (downloads the "base" model once, ~140MB) ===
python tools\build.py --edition lite
if not exist "dist\Lite\TranPose Studio Lite\TranPose Studio Lite.exe" (
    echo.
    echo The Lite build did not produce the expected app folder — scroll up for the error.
    echo.
    pause
    exit /b 1
)


echo === [6/6] Building the Windows installer(s) (Inno Setup) ===
set "ISCC="
if exist "!PF86!\Inno Setup 6\ISCC.exe" set "ISCC=!PF86!\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "!PF64!\Inno Setup 6\ISCC.exe" set "ISCC=!PF64!\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo Inno Setup not found — downloading it ^(one-time, ~2MB^) ...
    curl -L -o innosetup.exe https://jrsoftware.org/download.php/is.exe
    if not exist innosetup.exe (
        echo.
        echo Could not download Inno Setup ^(no internet, or the URL changed^).
        echo Install it manually from https://jrsoftware.org/isinfo.php and then run:
        echo   "!PF86!\Inno Setup 6\ISCC.exe" /DEdition=Lite installer.iss
        echo.
        pause
        exit /b 1
    )
    echo Installing Inno Setup silently ...
    innosetup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
    REM Give the installer a moment in case /VERYSILENT returns just
    REM before the filesystem write is fully visible.
    timeout /t 2 /nobreak >nul
    if exist "!PF86!\Inno Setup 6\ISCC.exe" set "ISCC=!PF86!\Inno Setup 6\ISCC.exe"
    if not defined ISCC if exist "!PF64!\Inno Setup 6\ISCC.exe" set "ISCC=!PF64!\Inno Setup 6\ISCC.exe"
)

if not defined ISCC (
    echo.
    echo Could not install Inno Setup automatically.
    echo Install it manually from https://jrsoftware.org/isinfo.php and then run:
    echo   "!PF86!\Inno Setup 6\ISCC.exe" /DEdition=Lite installer.iss
    echo.
    pause
    exit /b 1
)

echo Using Inno Setup at: !ISCC!
"!ISCC!" /DEdition=Lite installer.iss
if errorlevel 1 (
    echo.
    echo ISCC.exe reported an error compiling the Lite installer — scroll up for details.
    echo.
    pause
    exit /b 1
)

echo.
set "OK=1"
if not exist "installer_output\TranPoseStudio-Lite-Setup-1.1.0.exe" set "OK="
if not defined OK goto :failed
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

:failed
echo An installer build did not produce the expected file — scroll up for the ISCC error.
pause
exit /b 1
