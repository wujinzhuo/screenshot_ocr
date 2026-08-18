@echo off
rem ---------------------------------------------------------------
rem  Keep this file pure ASCII and do NOT add "chcp" here.
rem  cmd.exe tracks its position in a .bat file by byte offset.
rem  Changing the code page halfway through desynchronizes that
rem  bookkeeping, so cmd may resume parsing in the middle of a
rem  multi-byte character and try to run the fragment as a command
rem  (the classic "'xxx' is not recognized as an internal command").
rem  All localized output is produced by build.py instead.
rem ---------------------------------------------------------------

setlocal
cd /d "%~dp0"

rem Make Python emit UTF-8 so that piping the log to a file stays readable.
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo ================================================================
echo  ScreenshotOCR - Windows build
echo ================================================================
echo.
echo  usage:
echo    build.bat              onedir build (recommended)
echo    build.bat --onefile    single-file exe
echo    build.bat --console    keep console window for debugging
echo    build.bat --zip        zip the result
echo    build.bat --icon-only  regenerate assets/icon.ico only
echo.

python build.py %*
set RESULT=%ERRORLEVEL%

echo.
if "%RESULT%"=="0" (
    echo BUILD OK
) else (
    echo BUILD FAILED with exit code %RESULT%
)

pause
exit /b %RESULT%
