@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 (
    echo.
    echo A instalacao falhou. Leia a mensagem acima para corrigir o problema.
    pause
    exit /b 1
)
echo.
echo Instalacao concluida.
pause
