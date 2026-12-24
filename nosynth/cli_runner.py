"""Backend runner and command builder for noai-watermark.

Wraps the ``noai-watermark`` CLI completely silently (no console window on
Windows) and translates stdout/stderr progress lines and exit codes into
structured events for the GUI.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

NOAI_GIT_SPEC = "git+https://github.com/mertizci/noai-watermark.git"


class OperationMode(str, Enum):
    REMOVE_WATERMARK = "remove_watermark"
    CHECK_AI = "check_ai"
    REMOVE_AI = "remove_ai"
    CLONE_METADATA = "clone_metadata"


@dataclass
class RunConfig:
    mode: OperationMode
    source: Path
    target: Path | None = None
    output: Path | None = None  # None means overwrite source (or target for clone)
    verbose: bool = False

    # Metadata options
    ai_only: bool = False
    remove_all_metadata: bool = False

    # Watermark removal options
    webp_quality: int | None = None
    strength: float = 0.15
    steps: int = 50
    model: str | None = None
    model_profile: str = "default"
    device: str = "auto"
    hf_token: str | None = None
    yes: bool = False


@dataclass
class RunResult:
    mode: OperationMode
    exit_code: int
    success: bool
    headline: str
    detail: str
    output_path: Path | None = None
    ai_detected: bool | None = None
    inspection_incomplete: bool = False
    logs: list[str] = field(default_factory=list)


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_STEP_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
_PCT_RE = re.compile(r"(\d{1,3})%")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from CLI output."""
    return _ANSI_RE.sub("", text)


def _candidate_noai_paths() -> list[Path]:
    """Return filesystem locations where ``noai-watermark.exe`` may reside."""
    py_dir = Path(sys.executable).resolve().parent
    return [
        py_dir / "noai-watermark.exe",
        py_dir / "Scripts" / "noai-watermark.exe",
        py_dir.parent / "Scripts" / "noai-watermark.exe",
    ]


def is_noai_installed() -> bool:
    """Return True if ``noai-watermark`` CLI or package is installed."""
    if shutil.which("noai-watermark"):
        return True
    if any(candidate.is_file() for candidate in _candidate_noai_paths()):
        return True
    return importlib.util.find_spec("noai_cli") is not None


def find_python_executable() -> Path:
    """Return ``python.exe`` alongside the current interpreter when available."""
    py_dir = Path(sys.executable).resolve().parent
    python_exe = py_dir / "python.exe"
    if python_exe.is_file():
        return python_exe
    return Path(sys.executable)


def find_noai_executable() -> list[str]:
    """Return the base command argv to invoke ``noai-watermark`` silently."""
    exe = shutil.which("noai-watermark")
    if exe:
        return [exe]

    for candidate in _candidate_noai_paths():
        if candidate.is_file():
            return [str(candidate)]

    # Fallback: invoke Python module directly
    return [
        str(find_python_executable()),
        "-c",
        "import noai_cli, sys; sys.exit(noai_cli.main())",
    ]


def build_command(config: RunConfig, *, force_yes: bool = False) -> list[str]:
    """Build the exact ``noai-watermark`` CLI argument list for *config*."""
    cmd = find_noai_executable()
    cmd.append(str(config.source))

    if config.mode == OperationMode.CLONE_METADATA:
        if config.target is None:
            raise ValueError("Target image is required for metadata cloning.")
        cmd.append(str(config.target))

    if config.output is not None:
        cmd.extend(["-o", str(config.output)])

    if config.verbose:
        cmd.append("-v")

    if config.mode == OperationMode.CHECK_AI:
        cmd.extend(["--metadata", "--check-ai"])
    elif config.mode == OperationMode.REMOVE_AI:
        cmd.extend(["--metadata", "--remove-ai"])
        if config.remove_all_metadata:
            cmd.append("--remove-all-metadata")
    elif config.mode == OperationMode.CLONE_METADATA:
        cmd.append("--metadata")
        if config.ai_only:
            cmd.append("-a")
    elif config.mode == OperationMode.REMOVE_WATERMARK:
        if config.webp_quality is not None:
            cmd.extend(["--webp-quality", str(config.webp_quality)])
        cmd.extend(["--strength", f"{config.strength:.2f}"])
        cmd.extend(["--steps", str(config.steps)])
        if config.model and config.model.strip():
            cmd.extend(["--model", config.model.strip()])
        cmd.extend(["--model-profile", config.model_profile])
        cmd.extend(["--device", config.device])
        if config.hf_token and config.hf_token.strip():
            cmd.extend(["--hf-token", config.hf_token.strip()])
        if config.yes or force_yes:
            cmd.append("-y")

    return cmd


def is_banner_line(clean: str) -> bool:
    """Return True if *clean* is part of the startup ASCII art banner."""
    if "─── noai-watermark" in clean:
        return True
    if any(ch in clean for ch in ("╔", "╗", "╚", "╝")):
        return True
    # Top row of ASCII logo has block characters without progress brackets
    if "███" in clean and "[" not in clean:
        return True
    return False


def parse_progress_line(line: str) -> tuple[int | None, str | None]:
    """Extract (percent 0..100 or None, clean status text or None) from a CLI line."""
    clean = strip_ansi(line).strip()
    if not clean or is_banner_line(clean):
        return None, None

    status = clean.lstrip("╰─ ").strip()
    if not status:
        return None, None

    # Check step progress like "Denoising [████░░] 3/8 | 4s elapsed..."
    step_match = _STEP_RE.search(status)
    if step_match and ("Denoising" in status or "elapsed" in status or "█" in status):
        cur = int(step_match.group(1))
        total = max(1, int(step_match.group(2)))
        pct = min(100, max(0, int(cur * 100 / total)))
        return pct, status

    # Check download progress like "45%  500MiB / 1.2GiB"
    pct_match = _PCT_RE.search(status)
    if pct_match and ("/" in status or "Complete" in status or "━" in status):
        pct = min(100, max(0, int(pct_match.group(1))))
        return pct, status

    if "✓" in status and ("Completed" in status or "Complete" in status):
        return 100, status

    return None, status


def interpret_result(
    config: RunConfig,
    exit_code: int,
    logs: list[str],
) -> RunResult:
    """Translate raw CLI exit code and output lines into a structured RunResult."""
    non_empty = [line for line in logs if line.strip()]
    last_lines = "\n".join(non_empty[-6:]) if non_empty else ""

    if config.mode == OperationMode.CHECK_AI:
        if exit_code == 0:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=True,
                ai_detected=True,
                headline="AI Metadata Detected",
                detail=last_lines or "Recognized AI metadata or C2PA credentials are present.",
                logs=logs,
            )
        if exit_code == 1:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=True,
                ai_detected=False,
                headline="No AI Metadata Found",
                detail=last_lines or "No recognized AI metadata or C2PA credentials were found.",
                logs=logs,
            )
        if exit_code == 2:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=False,
                ai_detected=None,
                inspection_incomplete=True,
                headline="Inspection Incomplete or Invalid Input",
                detail=last_lines or "Could not complete full metadata inspection.",
                logs=logs,
            )

    if config.mode == OperationMode.REMOVE_AI:
        out = config.output or config.source
        if exit_code == 0:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=True,
                ai_detected=False,
                headline="AI Metadata Removed",
                detail=last_lines or f"Saved cleaned image to {out}",
                output_path=out,
                logs=logs,
            )
        if exit_code == 2:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=False,
                inspection_incomplete=True,
                headline="Removed With Incomplete Verification",
                detail=last_lines or "Metadata was cleaned, but full verification was incomplete.",
                output_path=out if out.exists() else None,
                logs=logs,
            )
        return RunResult(
            mode=config.mode,
            exit_code=exit_code,
            success=False,
            headline="Metadata Removal Failed",
            detail=last_lines or f"Exited with code {exit_code}.",
            logs=logs,
        )

    if config.mode == OperationMode.CLONE_METADATA:
        out = config.output or config.target
        if exit_code == 0:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=True,
                headline="Metadata Cloned",
                detail=last_lines or f"Saved image with cloned metadata to {out}",
                output_path=out,
                logs=logs,
            )
        return RunResult(
            mode=config.mode,
            exit_code=exit_code,
            success=False,
            headline="Metadata Cloning Failed",
            detail=last_lines or f"Exited with code {exit_code}.",
            logs=logs,
        )

    # REMOVE_WATERMARK
    out = config.output or config.source
    if exit_code in (0, 2):
        # Exit code 2 on regenerate can occur when PNG/JPEG EXIF inspection is marked incomplete
        # even after pixel regeneration succeeded and wrote output.
        regenerated_ok = any("Pixel regeneration applied:" in line for line in logs)
        if exit_code == 0 or regenerated_ok:
            return RunResult(
                mode=config.mode,
                exit_code=exit_code,
                success=True,
                inspection_incomplete=(exit_code == 2),
                headline="Watermark Removal Complete",
                detail=last_lines or f"Saved regenerated image to {out}",
                output_path=out,
                logs=logs,
            )
    return RunResult(
        mode=config.mode,
        exit_code=exit_code,
        success=False,
        headline="Watermark Removal Failed",
        detail=last_lines or f"Exited with code {exit_code}.",
        logs=logs,
    )


def _silent_subprocess_kwargs() -> dict:
    """Return Windows-safe kwargs that guarantee zero visible console window."""
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        kwargs["startupinfo"] = si
    return kwargs


def check_pending_model_downloads(
    model_profile: str,
    custom_model: str | None,
) -> list[tuple[str, float | None]]:
    """Return uncached HuggingFace models that would need downloading."""
    from download_ui import get_models_to_download
    from watermark_profiles import get_model_id_for_profile

    model_id = (
        custom_model.strip()
        if custom_model and custom_model.strip()
        else get_model_id_for_profile(model_profile)
    )
    return get_models_to_download(model_id, model_profile)


def run_noai_command(
    config: RunConfig,
    *,
    force_yes: bool = False,
    on_output: Callable[[str, int | None, str | None], None] | None = None,
    register_process: Callable[[subprocess.Popen | None], None] | None = None,
) -> RunResult:
    """Execute ``noai-watermark`` silently and stream parsed output lines."""
    cmd = build_command(config, force_yes=force_yes)

    env = os.environ.copy()
    env["NO_COLOR"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
        **_silent_subprocess_kwargs(),
    )
    if register_process:
        register_process(proc)

    logs: list[str] = []
    try:
        assert proc.stdout is not None
        buf = ""
        while True:
            ch = proc.stdout.read(1)
            if ch == "" and proc.poll() is not None:
                break
            if not ch:
                continue
            if ch in ("\r", "\n"):
                if buf.strip():
                    clean = strip_ansi(buf).strip()
                    pct, status = parse_progress_line(clean)
                    if clean and not is_banner_line(clean):
                        # Avoid flooding logs with spinning braille animation frames
                        if not (clean.startswith(("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")) and "Processing" in clean):
                            if not logs or logs[-1] != clean:
                                logs.append(clean)
                    if on_output:
                        on_output(clean, pct, status)
                buf = ""
            else:
                buf += ch

        if buf.strip():
            clean = strip_ansi(buf).strip()
            pct, status = parse_progress_line(clean)
            logs.append(clean)
            if on_output:
                on_output(clean, pct, status)

        exit_code = proc.wait()
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if register_process:
            register_process(None)

    return interpret_result(config, exit_code, logs)


def install_noai_package(
    *,
    package_spec: str = NOAI_GIT_SPEC,
    on_output: Callable[[str], None] | None = None,
    register_process: Callable[[subprocess.Popen | None], None] | None = None,
) -> tuple[bool, list[str], str]:
    """Silently install ``noai-watermark`` via pip without any console window.

    Returns ``(success, logs, message)``.
    """
    if package_spec.startswith("git+") and not shutil.which("git"):
        msg = "Git is required to install noai-watermark from GitHub, but 'git' was not found on PATH."
        if on_output:
            on_output(msg)
        return False, [msg], msg

    cmd = [str(find_python_executable()), "-m", "pip", "install", package_spec]
    env = os.environ.copy()
    env["NO_COLOR"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
        **_silent_subprocess_kwargs(),
    )
    if register_process:
        register_process(proc)

    logs: list[str] = []
    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            clean = strip_ansi(raw_line).strip()
            if clean:
                logs.append(clean)
                if on_output:
                    on_output(clean)
        exit_code = proc.wait()
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if register_process:
            register_process(None)

    importlib.invalidate_caches()
    if exit_code == 0 and is_noai_installed():
        return True, logs, "noai-watermark installed successfully."

    tail = "\n".join(logs[-6:]) if logs else f"pip exited with code {exit_code}."
    return False, logs, tail
