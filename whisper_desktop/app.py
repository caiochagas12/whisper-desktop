"""Qt interface for Whisper Desktop."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QSettings
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QMainWindow, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
    QWidget)

from .core import JobOptions, LANGUAGES, MODELS, TranscriptionError, TranscriptionRunner, VIDEO_EXTENSIONS, VIDEO_FILTER


class Worker(QThread):
    file_changed = Signal(int, int, str)
    progress = Signal(int, str, object, str)
    succeeded = Signal(list, bool)
    failed = Signal(str, str, list)

    def __init__(self, files: list[Path], options: JobOptions) -> None:
        super().__init__()
        self.files, self.options = files, options
        self.runner = TranscriptionRunner()

    def cancel(self) -> None:
        self.runner.cancel()

    def run(self) -> None:
        try:
            results = self.runner.run(self.files, self.options,
                lambda current, total, path: self.file_changed.emit(current, total, path.name),
                lambda seconds, state, percent=None, phase="transcription": self.progress.emit(seconds, state, percent, phase))
            self.succeeded.emit([str(path) for result in results for path in result.outputs], self.runner.cancelled)
        except TranscriptionError as exc:
            self.failed.emit(str(exc), exc.details, [str(path) for path in exc.pending_files])
        except Exception as exc:
            self.failed.emit("Ocorreu um erro durante a transcrição.", f"{type(exc).__name__}: {exc}", [])


class DropArea(QFrame):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("dropArea")
        self.setAcceptDrops(True)
        self.label = QLabel("Solte vídeos aqui ou selecione arquivos")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        self.files_dropped.emit(paths)
        event.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Whisper Desktop")
        self.setMinimumWidth(540)
        self.setAcceptDrops(True)
        self.settings = QSettings("WhisperDesktop", "WhisperDesktop")
        self.files: list[Path] = []
        self.current_video = ""
        self._last_percent: int | None = None
        self.worker: Worker | None = None
        self.output_folder: Path | None = None
        self._build_ui()
        self._load_settings()
        self._setting_widgets = [self.model_combo, self.language_combo, self.txt_check,
                                 self.srt_check, self.destination_button,
                                 self.reset_destination_button]

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)
        heading = QHBoxLayout()
        title = QLabel("Whisper Desktop")
        title.setObjectName("title")
        heading.addWidget(title)
        heading.addStretch()
        heading.addWidget(QLabel("LOCAL · PRIVADO"))
        layout.addLayout(heading)

        self.drop_area = DropArea()
        drop_layout = QVBoxLayout(self.drop_area)
        drop_layout.setContentsMargins(15, 17, 15, 17)
        drop_layout.addWidget(self.drop_area.label)
        self.drop_area.files_dropped.connect(self.add_files)
        layout.addWidget(self.drop_area)
        file_row = QHBoxLayout()
        self.file_label = QLabel("Nenhum vídeo selecionado")
        self.file_label.setObjectName("muted")
        file_row.addWidget(self.file_label, 1)
        self.select_button = QPushButton("Selecionar vídeos")
        self.select_button.clicked.connect(self.choose_files)
        file_row.addWidget(self.select_button)
        layout.addLayout(file_row)

        options = QHBoxLayout()
        options.addWidget(QLabel("Modelo"))
        self.model_combo = QComboBox()
        self.model_combo.addItems(MODELS)
        options.addWidget(self.model_combo, 1)
        options.addWidget(QLabel("Idioma"))
        self.language_combo = QComboBox()
        self.language_combo.addItems(LANGUAGES)
        options.addWidget(self.language_combo, 1)
        layout.addLayout(options)

        formats = QHBoxLayout()
        formats.addWidget(QLabel("Formato"))
        self.txt_check = QCheckBox("TXT")
        self.txt_check.setChecked(True)
        self.srt_check = QCheckBox("SRT")
        formats.addWidget(self.txt_check)
        formats.addWidget(self.srt_check)
        formats.addStretch()
        layout.addLayout(formats)

        destination = QHBoxLayout()
        self.destination_label = QLabel("Ao lado de cada vídeo")
        self.destination_label.setObjectName("muted")
        destination.addWidget(self.destination_label, 1)
        self.destination_button = QPushButton("Escolher pasta")
        self.destination_button.clicked.connect(self.choose_destination)
        self.reset_destination_button = QPushButton("Padrão")
        self.reset_destination_button.clicked.connect(self.reset_destination)
        destination.addWidget(self.destination_button)
        destination.addWidget(self.reset_destination_button)
        layout.addLayout(destination)

        self.status_label = QLabel("Pronto para transcrever")
        self.status_label.setObjectName("status")
        layout.addWidget(self.status_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._last_percent = None
        layout.addWidget(self.progress_bar)
        actions = QHBoxLayout()
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        actions.addWidget(self.cancel_button)
        self.transcribe_button = QPushButton("Transcrever")
        self.transcribe_button.setObjectName("primary")
        self.transcribe_button.clicked.connect(self.start)
        actions.addWidget(self.transcribe_button, 1)
        layout.addLayout(actions)
        self.setCentralWidget(root)
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#111318; color:#eff1f5; font-family:'Segoe UI'; font-size:13px; }
            QLabel#title { font-size:20px; font-weight:650; }
            QLabel#muted { color:#9298a5; }
            QLabel#status { color:#c4cad5; }
            QFrame#dropArea { background:#191c23; border:1px dashed #414754; border-radius:12px; }
            QPushButton { background:#222630; border:1px solid #343a47; border-radius:8px; padding:9px 13px; }
            QPushButton:hover { background:#2b303c; }
            QPushButton:disabled { color:#666c78; }
            QPushButton#primary { background:#8299ff; color:#10131b; border:0; font-weight:650; padding:11px; }
            QComboBox { background:#1a1e26; border:1px solid #343a47; border-radius:7px; padding:8px; }
            QCheckBox { spacing:7px; }
            QProgressBar { background:#20232b; border:0; border-radius:4px; height:8px; text-align:center; color:transparent; }
            QProgressBar::chunk { background:#8299ff; border-radius:4px; }
        """)

    def _load_settings(self) -> None:
        self.model_combo.setCurrentText(str(self.settings.value("model", "turbo")))
        self.language_combo.setCurrentText(str(self.settings.value("language", "English")))
        self.txt_check.setChecked(self._setting_bool("txt", True))
        self.srt_check.setChecked(self._setting_bool("srt", False))

    def _setting_bool(self, key: str, default: bool) -> bool:
        value = self.settings.value(key, default)
        return value if isinstance(value, bool) else str(value).strip().lower() in {"true", "1", "yes"}

    def _save_settings(self) -> None:
        self.settings.setValue("model", self.model_combo.currentText())
        self.settings.setValue("language", self.language_combo.currentText())
        self.settings.setValue("txt", self.txt_check.isChecked())
        self.settings.setValue("srt", self.srt_check.isChecked())

    def choose_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Selecionar vídeos", "", VIDEO_FILTER)
        self.add_files([Path(path) for path in paths])

    def add_files(self, paths: list[Path]) -> None:
        known = {str(path.resolve()).casefold() for path in self.files}
        for path in paths:
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS and str(path.resolve()).casefold() not in known:
                self.files.append(path)
                known.add(str(path.resolve()).casefold())
        self.file_label.setText("Nenhum vídeo selecionado" if not self.files else f"{len(self.files)} vídeo(s) na fila · {self.files[0].name}")
        self._update_enabled()

    def choose_destination(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta de saída")
        if folder:
            self.output_folder = Path(folder)
            self.destination_label.setText(str(self.output_folder))

    def reset_destination(self) -> None:
        self.output_folder = None
        self.destination_label.setText("Ao lado de cada vídeo")

    def start(self) -> None:
        if not self.files:
            self.choose_files()
        if not self.files:
            return
        formats = tuple(fmt for fmt, checked in (("txt", self.txt_check.isChecked()), ("srt", self.srt_check.isChecked())) if checked)
        if not formats:
            QMessageBox.information(self, "Formato de saída", "Selecione TXT, SRT ou ambos.")
            return
        language_name = self.language_combo.currentText()
        options = JobOptions(self.model_combo.currentText(), LANGUAGES[language_name], formats, self.output_folder)
        self._save_settings()
        self.worker = Worker(self.files.copy(), options)
        self.worker.file_changed.connect(self._file_changed)
        self.worker.progress.connect(self._progress)
        self.worker.succeeded.connect(self._finished)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._worker_thread_finished)
        self.worker.start()
        self.progress_bar.setRange(0, 0)
        self.status_label.setText("Iniciando…")
        self.cancel_button.setEnabled(True)
        self._update_enabled()

    def _file_changed(self, current: int, total: int, name: str) -> None:
        self.current_video = f"Vídeo {current} de {total} · {name}"
        self._last_percent = None
        self.progress_bar.setRange(0, 0)
        self.status_label.setText(f"Vídeo {current} de {total} · {name}")

    def _progress(self, seconds: int, state: str, percent: int | None = None, phase: str = "transcription") -> None:
        if phase == "retry":
            self.status_label.setText(f"{self.current_video} · {state}")
            self.progress_bar.setRange(0, 0)
            return
        phase_label = "Download do modelo" if phase == "download" else state
        percent_label = f" · {percent}%" if percent is not None else ""
        self.status_label.setText(f"{self.current_video} · {phase_label}{percent_label} · {seconds}s")
        if percent is not None:
            self._last_percent = percent
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(percent)
        elif self._last_percent is None:
            self.progress_bar.setRange(0, 0)

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.status_label.setText("Cancelando…")
            self.cancel_button.setEnabled(False)

    def _finished(self, paths: list[str], cancelled: bool) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if paths else 0)
        self.status_label.setText("Transcrição cancelada" if cancelled else f"Concluído · {len(paths)} arquivo(s) criado(s)")
        self._reset_after_job()
        if paths and not cancelled:
            answer = QMessageBox.question(self, "Transcrição concluída", f"{len(paths)} arquivo(s) criado(s).\n\nAbrir pasta de saída?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                import os
                os.startfile(str(Path(paths[-1]).parent))

    def _failed(self, message: str, details: str, pending_files: list[str]) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText("Transcrição interrompida")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Erro na transcrição")
        self.files = [Path(path) for path in pending_files]
        if pending_files:
            box.setText(f"{message}\n\nO vídeo afetado e os vídeos restantes continuam na fila para reenvio manual.")
            self.file_label.setText(f"{len(self.files)} vídeo(s) na fila · {self.files[0].name}")
        else:
            box.setText(message)
        box.setDetailedText(details or "Sem detalhes técnicos disponíveis.")
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()
        self.current_video = ""
        self.cancel_button.setEnabled(False)
        self._update_enabled()

    def _reset_after_job(self) -> None:
        self.files.clear()
        self.current_video = ""
        self.file_label.setText("Nenhum vídeo selecionado")
        self.cancel_button.setEnabled(False)
        self._update_enabled()

    def _worker_thread_finished(self) -> None:
        self.worker = None
        self._update_enabled()

    def _update_enabled(self) -> None:
        busy = self.worker is not None and self.worker.isRunning()
        self.transcribe_button.setEnabled(not busy)
        self.select_button.setEnabled(not busy)
        self.setAcceptDrops(not busy)
        self.drop_area.setAcceptDrops(not busy)
        for widget in self._setting_widgets:
            widget.setEnabled(not busy)

    def closeEvent(self, event) -> None:
        self._save_settings()
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(4000)
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Whisper Desktop")
    app.setOrganizationName("WhisperDesktop")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
