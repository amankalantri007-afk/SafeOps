@echo off
title SafeOps
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First start: setting up Python. This needs internet and takes a minute.
    python -m venv .venv || goto failed
    .venv\Scripts\python -m pip install -q -r requirements.txt || goto failed
)
if not exist "console\web\dist\index.html" (
    echo First start: building the screen.
    pushd console\web
    call npm install --no-fund || goto failed
    call npm run build || goto failed
    popd
)

.venv\Scripts\python -m console %*
pause
exit /b

:failed
echo.
echo Setup did not finish. The message above says why.
pause
