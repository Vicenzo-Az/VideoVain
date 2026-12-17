"""VideoVain: interface gráfica."""
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import media

TITLE = "VideoVain — Video Processing, Recovery & Compression"
RESOLUTIONS = {"Original": None, "1080p": 1080, "720p": 720, "480p": 480}
FILETYPES = [("Vídeos", "*.mp4 *.mov *.mkv *.m4v *.3gp *.avi"), ("Todos", "*.*")]
LOG_PATH = Path(tempfile.gettempdir()) / "VideoVain.log"


def size_text(n):
    return f"{n / 1024**3:.2f} GB" if n >= 1024**3 else f"{n / 1024**2:.1f} MB"


def time_text(seconds):
    if not seconds:
        return "duração desconhecida"
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.minsize(640, 380)
        self.events = queue.Queue()
        self.job = None
        self.worker = None
        self.outdir_to_open = None
        self.start_buttons = []

        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=10, pady=10)
        self._build_compress(tabs)
        self._build_repair(tabs)
        self._build_footer()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._poll)

    # ---------- construção ----------
    def _file_row(self, parent, row, label, var, command):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", padx=6)
        ttk.Button(parent, text="Procurar…", command=command).grid(row=row, column=2)

    def _pick_video(self, var, outdir=None, info=None):
        path = filedialog.askopenfilename(filetypes=FILETYPES)
        if not path:
            return
        var.set(path)
        if outdir is not None:
            outdir.set(str(Path(path).parent))
        if info is not None:
            text = size_text(os.path.getsize(path))
            try:
                duration, video = media.video_info(path)
                text += (f" · {time_text(duration)} · {video.get('codec_name')} "
                         f"{video['width']}x{video['height']}")
            except (RuntimeError, OSError):
                text += " · o FFmpeg não consegue ler este arquivo"
            info.set(text)

    def _pick_dir(self, var):
        path = filedialog.askdirectory()
        if path:
            var.set(path)

    def _tab(self, tabs, title):
        frame = ttk.Frame(tabs, padding=12)
        frame.columnconfigure(1, weight=1)
        tabs.add(frame, text=title)
        return frame

    def _build_compress(self, tabs):
        f = self._tab(tabs, "Comprimir")
        self.c_src, self.c_out, self.c_info = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._file_row(f, 0, "Vídeo", self.c_src,
                       lambda: self._pick_video(self.c_src, self.c_out, self.c_info))
        ttk.Label(f, textvariable=self.c_info).grid(row=1, column=1, sticky="w", padx=6)
        self._file_row(f, 2, "Pasta de saída", self.c_out, lambda: self._pick_dir(self.c_out))

        self.quality = tk.StringVar(value="Equilibrado")
        self.resolution = tk.StringVar(value="Original")
        self.fmt = tk.StringVar(value="MP4")
        self.codec = tk.StringVar(value="H.264")
        options = [("Qualidade", self.quality, list(media.CRF["H.264"])),
                   ("Resolução", self.resolution, list(RESOLUTIONS)),
                   ("Formato", self.fmt, ["MP4", "MKV", "MOV"]),
                   ("Codec", self.codec, list(media.CRF))]
        for row, (label, var, values) in enumerate(options, start=3):
            ttk.Label(f, text=label).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Combobox(f, textvariable=var, values=values, state="readonly",
                         width=18).grid(row=row, column=1, sticky="w", padx=6)
        self._start_button(f, 7, "Comprimir", self.start_compress)

    def _build_repair(self, tabs):
        f = self._tab(tabs, "Reparar")
        self.r_src, self.r_out, self.r_info = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.r_ref = tk.StringVar()
        self.r_salvage = tk.BooleanVar(value=False)
        self._file_row(f, 0, "Vídeo danificado", self.r_src,
                       lambda: self._pick_video(self.r_src, self.r_out, self.r_info))
        ttk.Label(f, textvariable=self.r_info).grid(row=1, column=1, sticky="w", padx=6)
        self._file_row(f, 2, "Pasta de saída", self.r_out, lambda: self._pick_dir(self.r_out))
        self._file_row(f, 3, "Referência (opcional)", self.r_ref,
                       lambda: self._pick_video(self.r_ref))
        ttk.Label(f, text="Um vídeo íntegro do mesmo aparelho e configurações. "
                          "Necessário quando o arquivo nem abre (MP4/MOV).",
                  wraplength=420).grid(row=4, column=1, sticky="w", padx=6)
        ttk.Checkbutton(f, variable=self.r_salvage,
                        text="Reencodar ignorando erros (use se o primeiro reparo "
                             "ainda tiver defeitos; é lento)").grid(
            row=5, column=1, sticky="w", padx=6, pady=6)
        self._start_button(f, 6, "Reparar", self.start_repair)

    def _start_button(self, parent, row, text, command):
        button = ttk.Button(parent, text=text, command=command)
        button.grid(row=row, column=1, sticky="w", padx=6, pady=10)
        self.start_buttons.append(button)

    def _build_footer(self):
        f = ttk.Frame(self, padding=(10, 0, 10, 10))
        f.pack(fill="x")
        self.bar = ttk.Progressbar(f, maximum=100)
        self.bar.pack(fill="x")
        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(f, textvariable=self.status).pack(side="left", pady=6)
        ttk.Button(f, text="Ver log", command=self.open_log).pack(side="right")
        ttk.Button(f, text="Abrir pasta", command=self.open_folder).pack(side="right", padx=6)
        self.cancel_button = ttk.Button(f, text="Cancelar", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="right")

    # ---------- ações ----------
    def _check_paths(self, src, outdir):
        if not Path(src).is_file():
            messagebox.showerror("VideoVain", "Escolha um arquivo de vídeo.")
        elif not Path(outdir).is_dir():
            messagebox.showerror("VideoVain", "Escolha uma pasta de saída válida.")
        else:
            return True
        return False

    def _enough_space(self, src, outdir):
        need = int(os.path.getsize(src) * 1.1)
        if shutil.disk_usage(outdir).free >= need:
            return True
        return messagebox.askyesno(
            "Pouco espaço", f"A pasta de saída tem menos de {size_text(need)} livres. "
                            "Continuar mesmo assim?")

    def start_compress(self):
        src, outdir = self.c_src.get(), self.c_out.get()
        if not self._check_paths(src, outdir) or not self._enough_space(src, outdir):
            return
        codec, quality = self.codec.get(), self.quality.get()
        height = RESOLUTIONS[self.resolution.get()]
        suffix = "." + self.fmt.get().lower()

        def work(job):
            duration, _ = media.video_info(src)
            dst = media.free_name(outdir, Path(src).stem + "_comprimido", suffix)
            self._stage("Comprimindo…", duration)
            clean = job.ffmpeg(media.compress_cmd(src, dst, codec, quality, height),
                               dst, duration, self._progress)
            before, after = os.path.getsize(src), os.path.getsize(dst)
            text = f"Arquivo salvo em:\n{dst}\n\n{size_text(before)} → {size_text(after)}"
            if after >= before:
                text += "\n\nA saída não ficou menor. Tente “Arquivo menor” ou outra resolução."
            if not clean:
                text += "\n\nO FFmpeg relatou erros. Confira o vídeo."
            return text

        self._launch(work, outdir)

    def start_repair(self):
        src, outdir, ref = self.r_src.get(), self.r_out.get(), self.r_ref.get()
        salvage = self.r_salvage.get()
        if not self._check_paths(src, outdir) or not self._enough_space(src, outdir):
            return

        def work(job):
            self._stage("Analisando…", None)
            if media.looks_zeroed(src):
                raise RuntimeError("As amostras do arquivo contêm só zeros: os dados "
                                   "parecem perdidos e não há o que reconstruir.")
            try:
                duration, _ = media.video_info(src)
                readable = True
            except RuntimeError:
                duration, readable = None, False

            if readable:
                suffix = Path(src).suffix.lower()
                if salvage:
                    suffix, build = ".mp4", media.salvage_cmd
                    self._stage("Reencodando…", duration)
                else:
                    suffix = suffix if suffix in (".mp4", ".mov", ".mkv") else ".mkv"
                    build = media.remux_cmd
                    self._stage("Reconstruindo (remux)…", duration)
                dst = media.free_name(outdir, Path(src).stem + "_reparado", suffix)
                clean = job.ffmpeg(build(src, dst), dst, duration, self._progress)
            else:
                if Path(src).suffix.lower() not in media.UNTRUNC_EXTS:
                    raise RuntimeError("O FFmpeg não abre o arquivo, e o untrunc só "
                                       "trata MP4, MOV, M4V e 3GP.")
                if not Path(ref).is_file():
                    raise RuntimeError("Este arquivo não abre (provavelmente falta o "
                                       "índice). Escolha um vídeo de referência.")
                self._stage("Reparando com untrunc… (sem porcentagem)", None)
                dst, clean = media.untrunc_repair(job, src, ref, outdir)

            try:
                length = time_text(media.video_info(dst)[0])
            except RuntimeError:
                length = "não foi possível ler o resultado"
            text = (f"Arquivo salvo em:\n{dst}\n\nDuração do resultado: {length}\n"
                    "Confira início, meio, fim e áudio.")
            if not clean:
                text += "\n\nHouve erros durante o processo; o resultado pode estar incompleto."
            return text

        self._launch(work, outdir)

    # ---------- execução ----------
    def _launch(self, work, outdir):
        self.job = media.Job(LOG_PATH)
        self.outdir_to_open = outdir
        for b in self.start_buttons:
            b.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        job = self.job

        def target():
            try:
                self.events.put(("done", work(job)))
            except media.Cancelled:
                self.events.put(("cancelled", None))
            except Exception as e:  # qualquer falha vira mensagem na tela
                self.events.put(("error", str(e)))

        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def _stage(self, text, duration):
        self.events.put(("stage", (text, bool(duration))))

    def _progress(self, percent):
        self.events.put(("progress", percent))

    def _poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "progress":
                    self.bar["value"] = value
                elif kind == "stage":
                    text, has_percent = value
                    self.status.set(text)
                    self.bar.stop()
                    self.bar.configure(mode="determinate" if has_percent else "indeterminate")
                    self.bar["value"] = 0
                    if not has_percent:
                        self.bar.start(15)
                else:
                    self._finish(kind, value)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _finish(self, kind, message):
        self.bar.stop()
        self.bar.configure(mode="determinate")
        self.bar["value"] = 100 if kind == "done" else 0
        for b in self.start_buttons:
            b.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.status.set({"done": "Concluído.", "cancelled": "Cancelado.",
                         "error": "Falhou."}[kind])
        if kind == "done":
            messagebox.showinfo("VideoVain", message)
        elif kind == "error":
            messagebox.showerror("VideoVain", message)

    def cancel(self):
        if self.job:
            self.status.set("Cancelando…")
            self.job.cancel()

    def _close(self):
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("VideoVain", "Cancelar o processamento e sair?"):
                return
            self.job.cancel()
            self.worker.join(timeout=10)
        self.destroy()

    def _open(self, path):
        if sys.platform == "win32":
            os.startfile(path)

    def open_folder(self):
        if self.outdir_to_open:
            self._open(self.outdir_to_open)

    def open_log(self):
        if LOG_PATH.exists():
            self._open(LOG_PATH)


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texto nítido em telas com escala
        except (AttributeError, OSError):
            pass
    App().mainloop()
