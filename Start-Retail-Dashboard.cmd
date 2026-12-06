@echo off
setlocal
pushd "%~dp0" || exit /b 1

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import fastapi, retail_intelligence, streamlit, uvicorn" >nul 2>nul
    if not errorlevel 1 goto launch
)

set "UV="
for %%I in (uv.exe) do set "UV=%%~$PATH:I"
if not defined UV if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe" set "UV=%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe"
if not defined UV if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV (
    echo Install uv once, then reopen this launcher.
    echo https://docs.astral.sh/uv/getting-started/installation/#winget
    goto failed
)

echo Preparing the project's Python environment...
"%UV%" sync --locked
if errorlevel 1 goto failed

:launch
".venv\Scripts\python.exe" -m retail_intelligence.local %*
set "RETAIL_EXIT=%ERRORLEVEL%"
popd
if not "%RETAIL_EXIT%"=="0" if /I not "%~1"=="--check" pause
exit /b %RETAIL_EXIT%

:failed
popd
if /I not "%~1"=="--check" pause
exit /b 1
