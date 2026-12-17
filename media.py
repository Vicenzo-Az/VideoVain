"""Chamadas ao FFmpeg, ffprobe e untrunc. Sem nada de interface aqui."""
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "bin"
EXT = ".exe" if sys.platform == "win32" else ""
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".3gp", ".avi"}
UNTRUNC_EXTS = {".mp4", ".mov", ".m4v", ".3gp"}

CRF = {
    "H.264": {"Alta qualidade": 20, "Equilibrado": 23, "Arquivo menor": 28},
    "H.265": {"Alta qualidade": 24, "Equilibrado": 28, "Arquivo menor": 32},
}


class Cancelled(Exception):
    pass


def find_tool(name):
    """Procura em bin/, em bin/<nome>/ e por último no PATH."""
    for path in (BASE / (name + EXT), BASE / name / (name + EXT)):
        if path.is_file():
            return str(path)
    return shutil.which(name)


def tool(name):
    path = find_tool(name)
    if not path:
        raise RuntimeError(f"{name} não encontrado. Coloque-o na pasta bin/.")
    return path


def probe(path):
    r = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, encoding="utf-8", errors="replace",
        creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "ffprobe não conseguiu ler o arquivo")
    return json.loads(r.stdout)


def video_info(path):
    """(duração em segundos ou None, stream de vídeo). Erro se não houver vídeo."""
    data = probe(path)
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video" and s.get("width")), None)
    if video is None:
        raise RuntimeError("Nenhuma faixa de vídeo legível.")
    try:
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError):
        duration = None
    return duration, video


def looks_zeroed(path, samples=16, size=65536):
    """True se todas as amostras espalhadas pelo arquivo forem zeros."""
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        for i in range(samples):
            f.seek(max(0, total - size) * i // (samples - 1))
            if f.read(size).strip(b"\0"):
                return False
    return True


def free_name(folder, stem, suffix):
    """Nome de saída que ainda não existe."""
    dst = Path(folder) / f"{stem}{suffix}"
    n = 2
    while dst.exists():
        dst = Path(folder) / f"{stem} ({n}){suffix}"
        n += 1
    return dst


def _faststart(dst):
    return ["-movflags", "+faststart"] if Path(dst).suffix.lower() in (".mp4", ".mov") else []


def _scale_filter(height):
    """Dimensões sempre pares. `height` vale para o lado menor (serve para vídeo em pé)."""
    if not height:
        return "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    return (f"scale=w='if(gte(iw,ih),-2,trunc(min({height},iw)/2)*2)'"
            f":h='if(gte(iw,ih),trunc(min({height},ih)/2)*2,-2)'")


def compress_cmd(src, dst, codec="H.264", quality="Equilibrado", height=None):
    cmd = [tool("ffmpeg"), "-hide_banner", "-n", "-i", str(src),
           "-map", "0:v:0", "-map", "0:a?",
           "-c:v", "libx264" if codec == "H.264" else "libx265",
           "-preset", "medium", "-crf", str(CRF[codec][quality]),
           "-pix_fmt", "yuv420p", "-vf", _scale_filter(height),
           "-c:a", "aac", "-b:a", "128k"]
    if codec == "H.265" and Path(dst).suffix.lower() in (".mp4", ".mov"):
        cmd += ["-tag:v", "hvc1"]
    return cmd + _faststart(dst) + ["-progress", "pipe:1", "-nostats", str(dst)]


def remux_cmd(src, dst):
    cmd = [tool("ffmpeg"), "-hide_banner", "-n", "-err_detect", "ignore_err",
           "-i", str(src), "-map", "0:v?", "-map", "0:a?"]
    if Path(dst).suffix.lower() == ".mkv":
        cmd += ["-map", "0:s?"]
    return cmd + ["-c", "copy"] + _faststart(dst) + [
        "-progress", "pipe:1", "-nostats", str(dst)]


def salvage_cmd(src, dst):
    return [tool("ffmpeg"), "-hide_banner", "-n", "-err_detect", "ignore_err",
            "-fflags", "+genpts+discardcorrupt", "-i", str(src),
            "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-vf", _scale_filter(None), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            ] + _faststart(dst) + ["-progress", "pipe:1", "-nostats", str(dst)]


class Job:
    """Executa um processo por vez e permite cancelar de outra thread."""

    def __init__(self, log_path):
        self.log_path = Path(log_path)
        self.log_path.write_text("", encoding="utf-8")
        self.cancelled = False
        self._proc = None
        self._lock = threading.Lock()

    def cancel(self):
        with self._lock:
            self.cancelled = True
            if self._proc and self._proc.poll() is None:
                self._proc.kill()

    def run(self, cmd, duration=None, on_progress=None, cwd=None):
        """Retorna o código de saída. Sem on_progress, todo o texto vai para o log."""
        with open(self.log_path, "a", encoding="utf-8") as log:
            log.write("\n$ " + subprocess.list2cmdline(cmd) + "\n")
            log.flush()
            with self._lock:
                if self.cancelled:
                    raise Cancelled
                self._proc = subprocess.Popen(
                    cmd, cwd=cwd, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE if on_progress else log, stderr=log,
                    encoding="utf-8", errors="replace", creationflags=NOWIN)
            if on_progress:
                for line in self._proc.stdout:
                    key, _, value = line.strip().partition("=")
                    if key == "out_time_us" and value.isdigit() and duration:
                        on_progress(min(100.0, int(value) / 1e6 / duration * 100))
                self._proc.stdout.close()
            code = self._proc.wait()
        if self.cancelled:
            raise Cancelled
        return code

    def tail(self, lines=8):
        text = self.log_path.read_text(encoding="utf-8", errors="replace")
        return "\n".join(text.strip().splitlines()[-lines:])

    def ffmpeg(self, cmd, dst, duration, on_progress):
        """Roda o FFmpeg; apaga a saída parcial se cancelar ou falhar.

        Retorna True se terminou sem erro, False se gerou saída apesar de erros.
        """
        dst = Path(dst)
        if dst.exists():
            raise RuntimeError(f"A saída já existe: {dst}")
        keep = False
        try:
            code = self.run(cmd, duration, on_progress)
            try:
                video_info(dst)
            except RuntimeError:
                raise RuntimeError("O FFmpeg não gerou um vídeo utilizável.\n\n" + self.tail())
            keep = True
            return code == 0
        finally:
            if not keep:
                dst.unlink(missing_ok=True)


def untrunc_repair(job, broken, reference, outdir):
    """Roda o untrunc e move o arquivo gerado para outdir.

    O nome que o untrunc dá à saída varia entre versões, então procuramos um
    arquivo de vídeo novo, com o nome do corrompido, nas duas pastas possíveis.
    """
    broken = Path(broken).resolve()
    reference = Path(reference).resolve()
    outdir = Path(outdir).resolve()
    folders = {broken.parent, outdir}
    before = {p for folder in folders for p in folder.iterdir()}

    def new_files():
        return [p for folder in folders for p in folder.iterdir()
                if p not in before and p.is_file()
                and p.name.startswith(broken.stem)
                and p.suffix.lower() in VIDEO_EXTS]

    try:
        code = job.run([tool("untrunc"), str(reference), str(broken)], cwd=outdir)
    except Cancelled:
        for p in new_files():
            p.unlink(missing_ok=True)
        raise

    found = [p for p in new_files() if p.stat().st_size > 0]
    if not found:
        raise RuntimeError("O untrunc não gerou um arquivo. Tente outro vídeo de "
                           "referência.\n\n" + job.tail())
    result = max(found, key=lambda p: p.stat().st_size)
    dst = free_name(outdir, broken.stem + "_reparado", result.suffix)
    shutil.move(result, dst)
    return dst, code == 0
