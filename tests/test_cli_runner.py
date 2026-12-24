"""Tests for nosynth.cli_runner and NoSynthWindow UI wiring."""

from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, PngImagePlugin

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nosynth.cli_runner import (
    NOAI_GIT_SPEC,
    OperationMode,
    RunConfig,
    build_command,
    find_noai_executable,
    install_noai_package,
    interpret_result,
    is_noai_installed,
    parse_progress_line,
    run_noai_command,
    strip_ansi,
)


class TestCommandBuilder(unittest.TestCase):
    def test_remove_watermark_all_options(self) -> None:
        cfg = RunConfig(
            mode=OperationMode.REMOVE_WATERMARK,
            source=Path("in.webp"),
            output=Path("out.webp"),
            verbose=True,
            webp_quality=85,
            strength=0.25,
            steps=30,
            model="custom/model",
            model_profile="ctrlregen",
            device="cuda",
            hf_token="hf_secret",
            yes=True,
        )
        cmd = build_command(cfg)
        self.assertIn("in.webp", cmd)
        self.assertEqual(cmd[cmd.index("-o") + 1], "out.webp")
        self.assertIn("-v", cmd)
        self.assertEqual(cmd[cmd.index("--webp-quality") + 1], "85")
        self.assertEqual(cmd[cmd.index("--strength") + 1], "0.25")
        self.assertEqual(cmd[cmd.index("--steps") + 1], "30")
        self.assertEqual(cmd[cmd.index("--model") + 1], "custom/model")
        self.assertEqual(cmd[cmd.index("--model-profile") + 1], "ctrlregen")
        self.assertEqual(cmd[cmd.index("--device") + 1], "cuda")
        self.assertEqual(cmd[cmd.index("--hf-token") + 1], "hf_secret")
        self.assertIn("-y", cmd)

    def test_check_ai_command(self) -> None:
        cfg = RunConfig(mode=OperationMode.CHECK_AI, source=Path("a.png"))
        cmd = build_command(cfg)
        self.assertIn("--metadata", cmd)
        self.assertIn("--check-ai", cmd)
        self.assertNotIn("-o", cmd)

    def test_remove_ai_command(self) -> None:
        cfg = RunConfig(
            mode=OperationMode.REMOVE_AI,
            source=Path("a.png"),
            output=Path("b.png"),
            remove_all_metadata=True,
            verbose=True,
        )
        cmd = build_command(cfg)
        self.assertIn("--metadata", cmd)
        self.assertIn("--remove-ai", cmd)
        self.assertIn("--remove-all-metadata", cmd)
        self.assertIn("-v", cmd)
        self.assertEqual(cmd[cmd.index("-o") + 1], "b.png")

    def test_clone_metadata_command(self) -> None:
        cfg = RunConfig(
            mode=OperationMode.CLONE_METADATA,
            source=Path("donor.png"),
            target=Path("target.png"),
            output=Path("cloned.png"),
            ai_only=True,
        )
        cmd = build_command(cfg)
        src_idx = cmd.index("donor.png")
        self.assertEqual(cmd[src_idx + 1], "target.png")
        self.assertIn("--metadata", cmd)
        self.assertIn("-a", cmd)
        self.assertEqual(cmd[cmd.index("-o") + 1], "cloned.png")

    def test_clone_requires_target(self) -> None:
        cfg = RunConfig(mode=OperationMode.CLONE_METADATA, source=Path("donor.png"))
        with self.assertRaises(ValueError):
            build_command(cfg)


class TestParsingAndResults(unittest.TestCase):
    def test_strip_ansi_and_parse_progress(self) -> None:
        raw = "\x1b[36m╰─ Denoising [████░░░░] 15/50 | 4s elapsed, ~9s left | cuda\x1b[0m"
        self.assertNotIn("\x1b", strip_ansi(raw))
        pct, status = parse_progress_line(raw)
        self.assertEqual(pct, 30)
        self.assertIn("Denoising", status or "")

    def test_parse_download_progress(self) -> None:
        pct, status = parse_progress_line("━━━━  45%  500MiB / 1.1GiB  •  20MiB/s")
        self.assertEqual(pct, 45)
        self.assertIn("45%", status or "")

    def test_interpret_check_ai_exit_codes(self) -> None:
        cfg = RunConfig(mode=OperationMode.CHECK_AI, source=Path("img.png"))
        self.assertTrue(interpret_result(cfg, 0, []).ai_detected)
        res_clean = interpret_result(cfg, 1, [])
        self.assertTrue(res_clean.success)
        self.assertFalse(res_clean.ai_detected)
        res_inc = interpret_result(cfg, 2, [])
        self.assertFalse(res_inc.success)
        self.assertTrue(res_inc.inspection_incomplete)

    def test_interpret_watermark_exit_2_with_regen(self) -> None:
        cfg = RunConfig(
            mode=OperationMode.REMOVE_WATERMARK,
            source=Path("in.jpg"),
            output=Path("out.jpg"),
        )
        res = interpret_result(
            cfg,
            2,
            [
                "Pixel regeneration applied: out.jpg",
                "Metadata inspection incomplete: JPEG APP11 C2PA and EXIF/XMP field inspection is not implemented",
            ],
        )
        self.assertTrue(res.success)
        self.assertTrue(res.inspection_incomplete)


class TestRealNoaiMetadataIntegration(unittest.TestCase):
    def test_noai_exe_found(self) -> None:
        exe = find_noai_executable()
        self.assertTrue(len(exe) >= 1)

    def test_silent_check_remove_and_clone_roundtrip(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ai_png = tmp_dir / "ai_donor.png"
            clean_png = tmp_dir / "clean_target.png"
            cleaned_out = tmp_dir / "cleaned_out.png"
            cloned_out = tmp_dir / "cloned_out.png"

            # Create an image carrying AI generation metadata ("parameters")
            img = Image.new("RGB", (64, 64), color=(120, 160, 200))
            meta = PngImagePlugin.PngInfo()
            meta.add_text("parameters", "a cute cat\nSteps: 20, Sampler: Euler a")
            img.save(ai_png, pnginfo=meta)

            img2 = Image.new("RGB", (64, 64), color=(40, 80, 120))
            img2.save(clean_png)

            # 1. Check AI on donor -> detected (exit 0)
            r1 = run_noai_command(
                RunConfig(mode=OperationMode.CHECK_AI, source=ai_png, verbose=True)
            )
            self.assertTrue(r1.success)
            self.assertTrue(r1.ai_detected)

            # 2. Check AI on clean -> not detected (exit 1 -> ai_detected=False)
            r2 = run_noai_command(RunConfig(mode=OperationMode.CHECK_AI, source=clean_png))
            self.assertTrue(r2.success)
            self.assertFalse(r2.ai_detected)

            # 3. Clone AI metadata to clean_target -> cloned_out
            r3 = run_noai_command(
                RunConfig(
                    mode=OperationMode.CLONE_METADATA,
                    source=ai_png,
                    target=clean_png,
                    output=cloned_out,
                    ai_only=True,
                )
            )
            self.assertTrue(r3.success)
            self.assertTrue(cloned_out.is_file())

            # Verify cloned_out now triggers AI metadata detection
            r4 = run_noai_command(RunConfig(mode=OperationMode.CHECK_AI, source=cloned_out))
            self.assertTrue(r4.ai_detected)

            # 4. Remove AI metadata -> cleaned_out
            r5 = run_noai_command(
                RunConfig(
                    mode=OperationMode.REMOVE_AI,
                    source=cloned_out,
                    output=cleaned_out,
                    remove_all_metadata=True,
                )
            )
            self.assertTrue(r5.success)
            self.assertTrue(cleaned_out.is_file())

            r6 = run_noai_command(RunConfig(mode=OperationMode.CHECK_AI, source=cleaned_out))
            self.assertTrue(r6.success)
            self.assertFalse(r6.ai_detected)


class TestAutoInstall(unittest.TestCase):
    def test_is_noai_installed_true_in_current_env(self) -> None:
        self.assertTrue(is_noai_installed())

    def test_is_noai_installed_false_when_missing(self) -> None:
        with (
            patch("nosynth.cli_runner.shutil.which", return_value=None),
            patch("nosynth.cli_runner._candidate_noai_paths", return_value=[]),
            patch("nosynth.cli_runner.importlib.util.find_spec", return_value=None),
        ):
            self.assertFalse(is_noai_installed())

    def test_install_requires_git_for_git_spec(self) -> None:
        seen: list[str] = []
        with patch("nosynth.cli_runner.shutil.which", return_value=None):
            ok, logs, msg = install_noai_package(on_output=seen.append)
        self.assertFalse(ok)
        self.assertIn("Git is required", msg)
        self.assertEqual(logs, seen)

    def test_install_runs_pip_with_git_url_silently(self) -> None:
        class FakeProc:
            def __init__(self) -> None:
                self.stdout = io.StringIO(
                    "Collecting noai-watermark\nSuccessfully installed noai-watermark\n"
                )
                self.pid = 1234

            def wait(self) -> int:
                return 0

        captured: dict = {}

        def fake_popen(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return FakeProc()

        lines: list[str] = []
        with (
            patch("nosynth.cli_runner.shutil.which", return_value="git.exe"),
            patch("nosynth.cli_runner.subprocess.Popen", side_effect=fake_popen),
            patch("nosynth.cli_runner.is_noai_installed", return_value=True),
        ):
            ok, logs, _msg = install_noai_package(on_output=lines.append)

        self.assertTrue(ok)
        self.assertEqual(captured["cmd"][-3:], ["pip", "install", NOAI_GIT_SPEC])
        self.assertEqual(NOAI_GIT_SPEC, "git+https://github.com/mertizci/noai-watermark.git")
        self.assertIn("Successfully installed noai-watermark", logs)


class TestOffscreenGUI(unittest.TestCase):
    def test_gui_modes_and_config(self) -> None:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt5.QtWidgets import QApplication
        from nosynth.ui import NoSynthWindow

        app = QApplication.instance() or QApplication([])
        win = NoSynthWindow()
        try:
            with TemporaryDirectory() as tmp:
                p = Path(tmp) / "sample.png"
                Image.new("RGB", (32, 32), (10, 20, 30)).save(p)
                win.source_drop.set_file(p)
                for mode in OperationMode:
                    win.tab_buttons[mode].click()
                    if mode == OperationMode.CLONE_METADATA:
                        win.target_drop.set_file(p)
                    cfg = win._build_config()
                    self.assertIsNotNone(cfg)
                    assert cfg is not None
                    self.assertEqual(cfg.mode, mode)
        finally:
            win.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
