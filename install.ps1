$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $Ffmpeg) { throw 'FFmpeg não foi encontrado no PATH. Instale FFmpeg e reabra o PowerShell.' }
$Python = Get-Command py -ErrorAction SilentlyContinue
if (-not $Python) { throw 'Python 3.13 não foi encontrado. Instale Python 3.13 e tente novamente.' }

Push-Location $ProjectRoot
try {
    & py -3.13 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar o ambiente virtual.' }
    $VenvPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao atualizar o pip.' }
    # CUDA 12.8 wheels support the RTX 50 series (Blackwell); CUDA runtime is packaged in PyTorch.
    & $VenvPython -m pip install torch --index-url https://download.pytorch.org/whl/cu128
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar PyTorch CUDA 12.8.' }
    & $VenvPython -m pip install -e . openai-whisper
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar o aplicativo e OpenAI Whisper.' }

    $ShortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Whisper Desktop.lnk'
    $Shell = New-Object -ComObject WScript.Shell
    $Shortcut = $Shell.CreateShortcut($ShortcutPath)
    $WindowedPython = Join-Path $ProjectRoot '.venv\Scripts\pythonw.exe'
    $Shortcut.TargetPath = $WindowedPython
    $Shortcut.Arguments = '-m whisper_desktop.app'
    $Shortcut.WorkingDirectory = $ProjectRoot
    $Shortcut.WindowStyle = 1
    $Shortcut.Description = 'Transcrição local de vídeos com OpenAI Whisper'
    $Shortcut.Save()
    Write-Host "Instalação concluída. Atalho criado em: $ShortcutPath"
    Write-Host 'O primeiro uso de cada modelo baixa os pesos correspondentes.'
} finally { Pop-Location }
