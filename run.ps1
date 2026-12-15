$ErrorActionPreference = 'Stop'
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw 'Execute install.ps1 primeiro.' }
& $Python -m whisper_desktop.app
