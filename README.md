# VideoVain — Video Processing, Recovery & Compression

App desktop para Windows 10/11 que comprime vídeos e tenta reparar arquivos danificados.
Tudo é processado localmente e o arquivo original não é alterado.

## Preparar

1. Instale o uv: `winget install astral-sh.uv`
2. Coloque os binários em `bin\`:

```
bin\ffmpeg.exe
bin\ffprobe.exe
bin\untrunc\untrunc.exe   (mais as DLLs que vierem no zip)
```

- FFmpeg (essentials): https://gyan.dev/ffmpeg/builds
- untrunc: https://github.com/anthwlock/untrunc/releases/latest

## Rodar

```
uv run app.py
```

## Gerar o executável

```
powershell -ExecutionPolicy Bypass -File build.ps1
```

Copie a pasta `dist\VideoVain` inteira. Python não precisa estar instalado.

## Limites

- Reparo não é garantido. Dados perdidos ou sobrescritos não voltam.
- Trabalhe com uma cópia se o disco ou cartão de origem estiver com defeito.
- A integração com o untrunc ainda não foi testada com o programa real.
- Na compressão, legendas não são copiadas e vídeo de 10 bits/HDR vira 8 bits.
- Log da última execução: `%TEMP%\VideoVain.log`
