@echo off
setlocal
pushd "%~dp0" || exit /b 1
where pwsh.exe >nul 2>nul
if errorlevel 1 (
    wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh up
) else (
    pwsh.exe -NoProfile -File "local\windows.ps1" -Action up
)
if errorlevel 1 (
    echo No se pudo iniciar Infinity Boost. Consulta local\README.md
    popd
    pause
    exit /b 1
)
popd
start "" "http://127.0.0.1:13000/api/local/profiles"
