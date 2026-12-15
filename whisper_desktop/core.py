"""Transcription queue and filesystem behavior, independent of Qt."""

from __future__ import annotations

import queue
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

MODELS = ("turbo", "large-v3", "medium", "small", "base", "tiny")
LANGUAGES = {"English": "en", "Português": "pt", "Español": "es", "Français": "fr", "Deutsch": "de", "日本語": "ja", "Automático": None}
VIDEO_FILTER = "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.mpeg *.mpg *.wmv *.flv *.ts *.3gp)"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".mpeg", ".mpg", ".wmv", ".flv", ".ts", ".3gp"}


@dataclass(frozen=True)
class JobOptions:
    model: str = "turbo"
    language: str | None = "en"
    formats: tuple[str, ...] = ("txt",)
    output_folder: Path | None = None


@dataclass(frozen=True)
class JobResult:
    source: Path
    outputs: tuple[Path, ...]


class TranscriptionError(RuntimeError):
    def __init__(self, message: str, details: str = "", pending_files: Sequence[Path] = ()) -> None:
        super().__init__(message)
        self.details = details
        self.pending_files = tuple(pending_files)


def destination_for(source: Path, output_folder: Path | None) -> Path:
    return output_folder if output_folder is not None else source.parent


def available_stem(folder: Path, stem: str, formats: Sequence[str]) -> str:
    """Choose one shared filename stem that does not overwrite any requested output."""
    candidate, index = stem, 1
    while any((folder / f"{candidate}.{ext}").exists() for ext in formats):
        candidate, index = f"{stem} ({index})", index + 1
    return candidate


class TranscriptionRunner:
    """Run Whisper's original local CLI; cancellation terminates its subprocess."""

    def __init__(self, python: str | None = None) -> None:
        executable = python or sys.executable
        if python is None and Path(executable).name.lower() == "pythonw.exe":
            executable = str(Path(executable).with_name("python.exe"))
        self.python = executable
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            process = self._process
        if process and process.poll() is None:
            self._terminate_process(process)

    @staticmethod
    def _terminate_process(process: subprocess.Popen[str]) -> None:
        if os.name == "nt" and getattr(process, "pid", None):
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
                return
            except (OSError, subprocess.TimeoutExpired):
                pass
        process.terminate()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def run(self, files: Sequence[Path], options: JobOptions,
            on_file: Callable[[int, int, Path], None] = lambda *_: None,
            on_progress: Callable[..., None] = lambda *_: None) -> list[JobResult]:
        if not files:
            return []
        if not options.formats or any(fmt not in ("txt", "srt") for fmt in options.formats):
            raise ValueError("Selecione TXT, SRT ou ambos.")
        results: list[JobResult] = []
        for index, source in enumerate(files, start=1):
            if self._cancelled.is_set():
                break
            on_file(index, len(files), source)
            output_dir = destination_for(source, options.output_folder)
            output_dir.mkdir(parents=True, exist_ok=True)
            attempt = 0
            while not self.cancelled:
                with tempfile.TemporaryDirectory(prefix="whisper-desktop-") as temporary:
                    staging = Path(temporary)
                    produced: list[Path] = []
                    command = [self.python, "-m", "whisper", str(source), "--model", options.model,
                               "--output_dir", str(staging), "--output_format", "all", "--verbose", "False"]
                    if options.language:
                        command.extend(["--language", options.language])
                    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    try:
                        child_env = os.environ.copy()
                        child_env["PYTHONUTF8"] = "1"
                        child_env["PYTHONIOENCODING"] = "utf-8"
                        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1,
                            creationflags=creation_flags, env=child_env)
                    except OSError as exc:
                        raise TranscriptionError("Não foi possível iniciar o Whisper.", str(exc)) from exc
                    with self._lock:
                        self._process = process
                    log: list[str] = []
                    last_percent: int | None = None
                    download_phase = False
                    start = time.monotonic()
                    elapsed = 0
                    def consume_line(line: str) -> None:
                        nonlocal download_phase, last_percent
                        log.append(line.rstrip())
                        lower = line.lower()
                        if "download" in lower or "baix" in lower:
                            download_phase = True
                        if "transcrib" in lower or "detecting language" in lower or re.search(r"\[\d{2}:\d{2}\.\d{3} -->", line):
                            download_phase = False
                        percent_match = re.search(r"(?<!\d)(\d{1,3})%", line)
                        if download_phase:
                            on_progress(elapsed, "Baixando modelo", int(percent_match.group(1)) if percent_match else None, "download")
                            if percent_match and int(percent_match.group(1)) >= 100:
                                download_phase = False
                        elif percent_match:
                            last_percent = min(100, int(percent_match.group(1)))
                            on_progress(elapsed, "Transcrevendo", last_percent, "transcription")
                    assert process.stdout is not None
                    lines: queue.Queue[str | None] = queue.Queue()
                    def read_output() -> None:
                        # tqdm updates use carriage returns, so split on both CR and LF.
                        chunk = ""
                        while True:
                            character = process.stdout.read(1)
                            if not character:
                                break
                            if character in "\r\n":
                                if chunk:
                                    lines.put(chunk)
                                    chunk = ""
                            else:
                                chunk += character
                        if chunk:
                            lines.put(chunk)
                        lines.put(None)
                    reader = threading.Thread(target=read_output, daemon=True)
                    reader.start()
                    while process.poll() is None:
                        if self._cancelled.is_set():
                            self._terminate_process(process)
                            try:
                                process.wait(timeout=3)
                            except subprocess.TimeoutExpired:
                                process.kill()
                            break
                        try:
                            line = lines.get(timeout=0.1)
                            if line is not None:
                                consume_line(line)
                        except queue.Empty:
                            pass
                        elapsed = int(time.monotonic() - start)
                        state = "Preparando áudio" if elapsed < 2 and last_percent is None else "Transcrevendo"
                        if attempt:
                            state = f"Nova tentativa · {state}"
                        on_progress(elapsed, state, last_percent, "transcription")
                    return_code = process.wait()
                    reader.join(timeout=1)
                    while not lines.empty():
                        line = lines.get_nowait()
                        if line is not None:
                            consume_line(line)
                    with self._lock:
                        self._process = None
                    if self._cancelled.is_set():
                        break
                    log_text = "\n".join(log).lower()
                    cuda_failure = any(token in log_text for token in
                                       ("torch.acceleratorerror", "cuda error", "cudnn_status"))
                    if cuda_failure and attempt == 0:
                        attempt += 1
                        on_progress(elapsed, "Falha na GPU. Reiniciando o vídeo", last_percent, "retry")
                        continue
                    if return_code or cuda_failure:
                        details = "\n".join(log[-80:]) or f"Whisper encerrou com código {return_code}."
                        message = (f"A nova tentativa por falha CUDA também falhou ao transcrever {source.name}."
                                   if cuda_failure else f"Falha ao transcrever {source.name}.")
                        raise TranscriptionError(message, details, files[index - 1:])
                    generated_files = {fmt: staging / f"{source.stem}.{fmt}" for fmt in options.formats}
                    for fmt, generated in generated_files.items():
                        if not generated.is_file():
                            raise TranscriptionError(f"O Whisper não gerou o arquivo {fmt.upper()} para {source.name}.", "\n".join(log[-80:]), files[index - 1:])

                    # Reserve the complete set together so TXT and SRT keep the same collision suffix.
                    while True:
                        chosen_stem = available_stem(output_dir, source.stem, options.formats)
                        targets = [output_dir / f"{chosen_stem}.{fmt}" for fmt in options.formats]
                        reserved: list[Path] = []
                        try:
                            for target in targets:
                                with target.open("xb"):
                                    pass
                                reserved.append(target)
                            break
                        except FileExistsError:
                            for target in reserved:
                                target.unlink(missing_ok=True)
                    try:
                        for fmt, target in zip(options.formats, targets):
                            with target.open("wb") as out, generated_files[fmt].open("rb") as inp:
                                shutil.copyfileobj(inp, out)
                            produced.append(target)
                    except OSError:
                        for target in reserved:
                            if target.exists() and target.stat().st_size == 0:
                                target.unlink(missing_ok=True)
                        raise
                    if produced:
                        results.append(JobResult(source, tuple(produced)))
                    break
        return results
