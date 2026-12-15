from __future__ import annotations

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from whisper_desktop.app import MainWindow


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_progress_keeps_current_video_and_shows_cli_percent(self):
        window = MainWindow()
        window._file_changed(2, 3, "aula.mp4")
        window._progress(9, "Transcrevendo", 42, "transcription")
        self.assertIn("Vídeo 2 de 3 · aula.mp4", window.status_label.text())
        self.assertIn("42%", window.status_label.text())
        self.assertEqual(window.progress_bar.value(), 42)
        window._progress(10, "Baixando modelo", 18, "download")
        self.assertIn("Download do modelo", window.status_label.text())
        self.assertIn("aula.mp4", window.status_label.text())
        window.close()

    def test_busy_job_locks_queue_and_configuration_controls(self):
        window = MainWindow()
        window.worker = SimpleNamespace(isRunning=lambda: True)
        window._update_enabled()
        self.assertFalse(window.select_button.isEnabled())
        self.assertFalse(window.transcribe_button.isEnabled())
        self.assertFalse(window.model_combo.isEnabled())
        self.assertFalse(window.language_combo.isEnabled())
        self.assertFalse(window.txt_check.isEnabled())
        self.assertFalse(window.destination_button.isEnabled())
        self.assertFalse(window.acceptDrops())
        self.assertFalse(window.drop_area.acceptDrops())
        window.worker = None
        window._update_enabled()
        self.assertTrue(window.select_button.isEnabled())
        self.assertTrue(window.acceptDrops())
        window.close()


if __name__ == "__main__":
    unittest.main()
