from __future__ import annotations

import io
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from whisper_desktop.core import JobOptions, TranscriptionRunner, available_stem, destination_for


class FakeProcess:
    def __init__(self, command, **kwargs):
        self.command = command
        self.stdout = io.StringIO("Transcribed fake video\n")
        self.code = 0
        self.terminated = False

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 1

    def kill(self):
        self.code = -9


class CoreTests(unittest.TestCase):
    def test_destination_defaults_next_to_video_or_uses_selected_folder(self):
        video = Path("/media/clip.mp4")
        self.assertEqual(destination_for(video, None), Path("/media"))
        self.assertEqual(destination_for(video, Path("/exports")), Path("/exports"))

    def test_collision_uses_incrementing_suffix(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "clip.txt").touch()
            (folder / "clip (1).srt").touch()
            self.assertEqual(available_stem(folder, "clip", ("txt", "srt")), "clip (2)")

    def test_runner_generates_multiple_formats_using_local_whisper_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "lecture.mp4"
            source.touch()
            calls = []

            def fake_popen(command, **kwargs):
                calls.append(command)
                output_dir = Path(command[command.index("--output_dir") + 1])
                for fmt in ("txt", "srt"):
                    (output_dir / f"lecture.{fmt}").write_text("simulated transcript", encoding="utf-8")
                return FakeProcess(command, **kwargs)

            with patch("whisper_desktop.core.subprocess.Popen", side_effect=fake_popen):
                results = TranscriptionRunner(python="python-under-test").run(
                    [source], JobOptions(model="turbo", language="en", formats=("txt", "srt")))
            self.assertEqual([p.name for p in results[0].outputs], ["lecture.txt", "lecture.srt"])
            self.assertEqual(len(calls), 1)
            self.assertTrue(all(call[1:3] == ["-m", "whisper"] for call in calls))
            self.assertEqual(calls[0][calls[0].index("--output_format") + 1], "all")
            self.assertTrue(all("--language" in call for call in calls))

    def test_runner_reports_cli_percent_and_forces_utf8_child_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "lecture.mp4"
            source.touch()
            observed = []
            process_options = []

            def fake_popen(command, **kwargs):
                process_options.append(kwargs)
                output_dir = Path(command[command.index("--output_dir") + 1])
                (output_dir / "lecture.txt").write_text("simulated", encoding="utf-8")
                process = FakeProcess(command, **kwargs)
                process.stdout = io.StringIO("Downloading model 35%\rTranscribing 78%\r")
                return process

            with patch("whisper_desktop.core.subprocess.Popen", side_effect=fake_popen):
                TranscriptionRunner().run([source], JobOptions(), on_progress=lambda *args: observed.append(args))
            self.assertIn((0, "Baixando modelo", 35, "download"), observed)
            self.assertIn((0, "Transcrevendo", 78, "transcription"), observed)
            self.assertEqual(process_options[0]["env"]["PYTHONUTF8"], "1")
            self.assertEqual(process_options[0]["env"]["PYTHONIOENCODING"], "utf-8")

    def test_pythonw_parent_uses_console_python_for_whisper_child(self):
        with patch("whisper_desktop.core.sys.executable", r"C:\app\.venv\Scripts\pythonw.exe"):
            runner = TranscriptionRunner()
        self.assertEqual(runner.python, r"C:\app\.venv\Scripts\python.exe")

    def test_runner_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "clip.mp4"
            source.touch()
            (root / "clip.txt").write_text("keep", encoding="utf-8")

            def fake_popen(command, **kwargs):
                output_dir = Path(command[command.index("--output_dir") + 1])
                (output_dir / "clip.txt").write_text("new transcript", encoding="utf-8")
                return FakeProcess(command, **kwargs)

            with patch("whisper_desktop.core.subprocess.Popen", side_effect=fake_popen):
                result = TranscriptionRunner().run([source], JobOptions())[0]
            self.assertEqual(result.outputs[0].name, "clip (1).txt")
            self.assertEqual((root / "clip.txt").read_text(encoding="utf-8"), "keep")
            self.assertEqual(result.outputs[0].read_text(encoding="utf-8"), "new transcript")

    def test_cancel_terminates_a_silent_child_without_waiting_for_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "silent.mp4"
            source.touch()
            started = threading.Event()

            class SilentProcess(FakeProcess):
                def __init__(self, command, **kwargs):
                    self.command = command
                    self.stdout = io.StringIO("")
                    self.code = None
                    self.terminated = False
                    started.set()

                def poll(self):
                    return self.code

                def wait(self, timeout=None):
                    if timeout is not None and self.code is None:
                        raise subprocess.TimeoutExpired("whisper", timeout)
                    while self.code is None:
                        time.sleep(0.01)
                    return self.code

                def terminate(self):
                    self.terminated = True
                    self.code = -15

            runner = TranscriptionRunner()
            with patch("whisper_desktop.core.subprocess.Popen", side_effect=lambda command, **kwargs: SilentProcess(command, **kwargs)):
                result_holder = []
                thread = threading.Thread(target=lambda: result_holder.extend(runner.run([source], JobOptions())))
                thread.start()
                self.assertTrue(started.wait(2))
                runner.cancel()
                thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result_holder, [])
            self.assertTrue(runner.cancelled)


if __name__ == "__main__":
    unittest.main()
