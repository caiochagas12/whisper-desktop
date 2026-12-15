# Whisper Desktop

Transcreva vídeos no Windows 11 com o Whisper original da OpenAI. Selecione vários vídeos de uma vez e salve o texto em TXT, as legendas em SRT ou ambos. O áudio e as transcrições ficam no computador.

![Janela do Whisper Desktop com seleção de vídeos, modelo, idioma, formatos e pasta de saída](docs/whisper-desktop.png)

## Instalação

Você precisa de Python 3.13 de 64 bits com o inicializador `py` e de FFmpeg no `PATH`. Para usar a GPU, instale um driver NVIDIA compatível com CUDA 12.8. O instalador não configura o FFmpeg nem o driver.

1. Baixe o ZIP do repositório e extraia em uma pasta permanente ou clone o projeto.
2. Execute **Instalar.cmd**. O script cria um ambiente Python isolado em `.venv`, instala PySide6, PyTorch com CUDA 12.8 e OpenAI Whisper e cria um atalho na Área de Trabalho.
3. Abra **Whisper Desktop** pelo atalho. Também é possível executar `.\run.ps1` no PowerShell na pasta do projeto.

Reserve vários gigabytes para a instalação. Você precisa de internet para instalar as dependências e baixar cada modelo no primeiro uso. Depois do download, a transcrição funciona localmente, sem chave de API.

## Como transcrever

1. Arraste os vídeos para a janela ou clique em **Selecionar vídeos**.
2. Escolha o modelo e o idioma do áudio. A primeira execução usa `turbo` e inglês. Se preferir a detecção de idioma, escolha **Automático**.
3. Selecione **TXT** para texto, **SRT** para legendas ou ambos. Por padrão, cada resultado fica ao lado do vídeo de origem. Use **Escolher pasta** para reunir os resultados em outro lugar.
4. Clique em **Transcrever**. A fila processa um vídeo por vez. Você pode cancelar durante a execução ou abrir a pasta de saída ao concluir.

O aplicativo lembra o modelo, o idioma e os formatos. A pasta de destino volta ao padrão ao reabrir a janela. Quando o nome já existe, o novo arquivo recebe um sufixo como `(1)`.

## Desenvolvimento

A interface em `whisper_desktop/app.py` usa PySide6. O módulo `whisper_desktop/core.py` executa o Whisper em um processo separado, acompanha o progresso e salva os formatos selecionados sem sobrescrever arquivos existentes.

Após a instalação, execute na raiz do projeto

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Os testes em `tests/` simulam a transcrição e verificam a interface, o progresso, o cancelamento e os arquivos de saída. Uma transcrição real de um vídeo curto em inglês foi validada no Windows 11 com uma RTX 5060 Ti e o modelo `turbo`. A instalação em um Windows limpo e a transcrição de vídeos longos ainda não foram validadas.

Projeto independente que usa o OpenAI Whisper. A interface não é um produto oficial da OpenAI.

## Licença

O código do Whisper Desktop é distribuído sob a [licença MIT](LICENSE). As dependências e os modelos mantêm suas respectivas licenças.
