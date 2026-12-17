# Gera dist\VideoVain\VideoVain.exe
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
foreach ($f in "bin\ffmpeg.exe", "bin\ffprobe.exe") {
    if (-not (Test-Path $f)) { throw "Falta $f (veja o README)" }
}
if (-not (Test-Path "bin\untrunc\untrunc.exe")) {
    Write-Warning "Sem bin\untrunc\untrunc.exe: o app sera gerado sem reparo por referencia."
}
uv sync
uv run pyinstaller --noconfirm --clean --onedir --windowed --name VideoVain --add-data "bin;bin" app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }
Write-Host "Pronto: dist\VideoVain\VideoVain.exe"
