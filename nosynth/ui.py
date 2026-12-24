"""Simple PyQt5 GUI wrapper for noai-watermark."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image
from PyQt5.QtCore import QObject, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QIcon, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nosynth.cli_runner import (
    NOAI_GIT_SPEC,
    OperationMode,
    RunConfig,
    RunResult,
    _silent_subprocess_kwargs,
    check_pending_model_downloads,
    install_noai_package,
    is_noai_installed,
    run_noai_command,
)

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp);;All Files (*)"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


STYLESHEET = """
QMainWindow, QWidget#RootScrollContent {
    background-color: #111318;
    color: #e8ecf4;
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 10pt;
}
QScrollArea {
    border: none;
    background-color: #111318;
}
QFrame.Card {
    background-color: #1a1d25;
    border: 1px solid #282d3a;
    border-radius: 12px;
}
QFrame.DropBox {
    background-color: #151820;
    border: 1.5px dashed #3a4256;
    border-radius: 10px;
}
QFrame.DropBox[dragOver="true"] {
    border: 1.5px dashed #5b8cff;
    background-color: #1a2234;
}
QLabel.SectionTitle {
    font-size: 10.5pt;
    font-weight: 600;
    color: #f2f5fa;
}
QLabel.Muted {
    color: #939bb0;
    font-size: 9pt;
}
QLabel.WarningText {
    color: #f5b942;
    font-size: 9pt;
}
QPushButton.TabBtn {
    background-color: #1a1d25;
    color: #9ca5ba;
    border: 1px solid #282d3a;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton.TabBtn:hover {
    background-color: #222632;
    color: #e8ecf4;
}
QPushButton.TabBtn:checked {
    background-color: #3a6df0;
    border-color: #4f7ef5;
    color: #ffffff;
}
QPushButton.PrimaryBtn {
    background-color: #3a6df0;
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 11px 22px;
    font-size: 10.5pt;
    font-weight: 600;
}
QPushButton.PrimaryBtn:hover {
    background-color: #4a7bf5;
}
QPushButton.PrimaryBtn:disabled {
    background-color: #29334d;
    color: #7d87a1;
}
QPushButton.SecondaryBtn {
    background-color: #232834;
    color: #dce2ef;
    border: 1px solid #32394a;
    border-radius: 7px;
    padding: 6px 12px;
}
QPushButton.SecondaryBtn:hover {
    background-color: #2c3242;
}
QPushButton.PresetBtn {
    background-color: #202430;
    color: #b7c0d6;
    border: 1px solid #2f3648;
    border-radius: 6px;
    padding: 4px 9px;
    font-size: 8.5pt;
}
QPushButton.PresetBtn:hover {
    background-color: #2a3040;
    color: #ffffff;
}
QPushButton.DangerBtn {
    background-color: #8f2d36;
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 11px 18px;
    font-weight: 600;
}
QPushButton.DangerBtn:hover {
    background-color: #a83640;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background-color: #13161d;
    color: #e8ecf4;
    border: 1px solid #2d3344;
    border-radius: 7px;
    padding: 6px 9px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #4f7ef5;
}
QLineEdit:disabled, QSpinBox:disabled {
    color: #6b7285;
    background-color: #151820;
}
QCheckBox {
    spacing: 8px;
    color: #dce2ef;
}
QProgressBar {
    background-color: #13161d;
    border: 1px solid #2a3040;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background-color: #3a6df0;
    border-radius: 5px;
}
QFrame.ResultSuccess {
    background-color: #14251e;
    border: 1px solid #265941;
    border-radius: 10px;
}
QFrame.ResultWarn {
    background-color: #272115;
    border: 1px solid #634d22;
    border-radius: 10px;
}
QFrame.ResultError {
    background-color: #291619;
    border: 1px solid #6b2932;
    border-radius: 10px;
}
"""


def inspect_image_summary(path: Path) -> tuple[str, bool, str | None]:
    """Return (summary_text, is_animated_webp, format_name)."""
    try:
        with Image.open(path) as img:
            fmt = (img.format or path.suffix.lstrip(".")).upper()
            w, h = img.size
            frames = getattr(img, "n_frames", 1)
            animated = frames > 1
            size_kb = path.stat().st_size / 1024.0
            size_str = f"{size_kb:.0f} KB" if size_kb < 1024 else f"{size_kb / 1024:.1f} MB"
            extra = f" • Animated ({frames} frames)" if animated else ""
            return f"{fmt} • {w}×{h} • {size_str}{extra}", (fmt == "WEBP" and animated), fmt
    except Exception:
        return "Invalid or unreadable image file", False, None


class ImageDropZone(QFrame):
    """Drag-and-drop + browse card with thumbnail preview."""

    fileSelected = pyqtSignal(object)  # Path or None

    def __init__(self, title: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropBox")
        self.setProperty("class", "DropBox")
        self.setAcceptDrops(True)
        self.current_path: Path | None = None
        self.is_animated_webp = False
        self.image_format: str | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        self.thumb = QLabel("No\nImage")
        self.thumb.setFixedSize(68, 68)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet(
            "background-color: #101218; border: 1px solid #282d3a; "
            "border-radius: 8px; color: #6c748a; font-size: 8.5pt;"
        )
        layout.addWidget(self.thumb)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        self.title_lbl = QLabel(title)
        self.title_lbl.setProperty("class", "SectionTitle")
        self.path_lbl = QLabel(subtitle)
        self.path_lbl.setProperty("class", "Muted")
        self.path_lbl.setWordWrap(True)
        self.meta_lbl = QLabel("")
        self.meta_lbl.setProperty("class", "Muted")
        self.meta_lbl.hide()

        info_col.addWidget(self.title_lbl)
        info_col.addWidget(self.path_lbl)
        info_col.addWidget(self.meta_lbl)
        info_col.addStretch()
        layout.addLayout(info_col, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(6)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.setProperty("class", "SecondaryBtn")
        self.browse_btn.clicked.connect(self._browse)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setProperty("class", "SecondaryBtn")
        self.clear_btn.clicked.connect(self.clear)
        self.clear_btn.hide()
        btn_col.addWidget(self.browse_btn)
        btn_col.addWidget(self.clear_btn)
        btn_col.addStretch()
        layout.addLayout(btn_col)

    def _browse(self) -> None:
        start_dir = str(self.current_path.parent) if self.current_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Image", start_dir, IMAGE_FILTER
        )
        if file_path:
            self.set_file(Path(file_path))

    def set_file(self, path: Path) -> None:
        if not path.is_file():
            return
        self.current_path = path
        self.path_lbl.setText(str(path))
        summary, is_anim_webp, fmt = inspect_image_summary(path)
        self.is_animated_webp = is_anim_webp
        self.image_format = fmt
        self.meta_lbl.setText(summary)
        self.meta_lbl.show()
        self.clear_btn.show()

        pix = QPixmap(str(path))
        if not pix.isNull():
            scaled = pix.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.thumb.setPixmap(scaled)
        else:
            self.thumb.setPixmap(QPixmap())
            self.thumb.setText(fmt or "Image")

        self.fileSelected.emit(path)

    def clear(self) -> None:
        self.current_path = None
        self.is_animated_webp = False
        self.image_format = None
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("No\nImage")
        self.path_lbl.setText("Drag & drop a PNG, JPEG, or WebP image here")
        self.meta_lbl.hide()
        self.clear_btn.hide()
        self.fileSelected.emit(None)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in SUPPORTED_EXTS:
                    self.setProperty("dragOver", True)
                    self.style().unpolish(self)
                    self.style().polish(self)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: ANN001
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.suffix.lower() in SUPPORTED_EXTS and p.is_file():
                    self.set_file(p)
                    event.acceptProposedAction()
                    return
        event.ignore()


class DownloadCheckWorker(QObject):
    finished = pyqtSignal(object, object)  # RunConfig, list[(model_id, size_gb)] or Exception

    def __init__(self, config: RunConfig) -> None:
        super().__init__()
        self.config = config

    def run(self) -> None:
        try:
            pending = check_pending_model_downloads(
                self.config.model_profile, self.config.model
            )
            self.finished.emit(self.config, pending)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.finished.emit(self.config, exc)


def _terminate_subprocess_tree(proc: subprocess.Popen | None) -> None:
    """Terminate *proc* and any child processes without flashing a console."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                **_silent_subprocess_kwargs(),
            )
        else:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


class InstallWorker(QObject):
    outputLine = pyqtSignal(str)
    finished = pyqtSignal(bool, str)

    def __init__(self, package_spec: str = NOAI_GIT_SPEC) -> None:
        super().__init__()
        self.package_spec = package_spec
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        _terminate_subprocess_tree(self._proc)

    def run(self) -> None:
        try:
            ok, _logs, msg = install_noai_package(
                package_spec=self.package_spec,
                on_output=self.outputLine.emit,
                register_process=self._set_proc,
            )
            if self._cancelled:
                self.finished.emit(False, "Installation cancelled by user.")
            else:
                self.finished.emit(ok, msg)
        except Exception as exc:
            self.finished.emit(False, str(exc))

    def _set_proc(self, proc: subprocess.Popen | None) -> None:
        self._proc = proc


class ProcessWorker(QObject):
    outputLine = pyqtSignal(str, object, object)  # clean_line, pct|None, status|None
    finished = pyqtSignal(object)  # RunResult or Exception

    def __init__(self, config: RunConfig, force_yes: bool = False) -> None:
        super().__init__()
        self.config = config
        self.force_yes = force_yes
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        _terminate_subprocess_tree(self._proc)

    def run(self) -> None:
        try:
            result = run_noai_command(
                self.config,
                force_yes=self.force_yes,
                on_output=lambda line, pct, status: self.outputLine.emit(line, pct, status),
                register_process=self._set_proc,
            )
            if self._cancelled:
                result.success = False
                result.headline = "Operation Cancelled"
                result.detail = "Stopped by user."
            self.finished.emit(result)
        except Exception as exc:
            self.finished.emit(exc)

    def _set_proc(self, proc: subprocess.Popen | None) -> None:
        self._proc = proc


class NoSynthWindow(QMainWindow):
    """Main window exposing every capability of noai-watermark cleanly."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("NoSynth")
        self.setMinimumSize(680, 620)
        self.resize(740, 760)

        icon_path = Path(__file__).resolve().parent.parent / "assets" / "app_icon.png"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._thread: QThread | None = None
        self._worker: ProcessWorker | None = None
        self._dl_thread: QThread | None = None
        self._dl_worker: DownloadCheckWorker | None = None
        self._install_thread: QThread | None = None
        self._install_worker: InstallWorker | None = None
        self._current_mode = OperationMode.REMOVE_WATERMARK
        self._last_output_path: Path | None = None

        self._build_ui()
        self.setStyleSheet(STYLESHEET)
        self._on_mode_changed(OperationMode.REMOVE_WATERMARK)
        QTimer.singleShot(50, self._check_noai_on_startup)

    def _build_ui(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.setCentralWidget(scroll)

        root = QWidget()
        root.setObjectName("RootScrollContent")
        scroll.setWidget(root)

        main = QVBoxLayout(root)
        main.setContentsMargins(20, 18, 20, 20)
        main.setSpacing(14)

        # ── Header ───────────────────────────────────────────────────
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        app_title = QLabel("NoSynth")
        app_title.setStyleSheet("font-size: 17pt; font-weight: 700; color: #ffffff;")
        subtitle = QLabel("Remove SynthID / invisible AI watermarks and inspect, clean, or clone AI metadata")
        subtitle.setProperty("class", "Muted")
        title_box.addWidget(app_title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box, 1)
        main.addLayout(header)

        # ── Mode Tabs ────────────────────────────────────────────────
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(8)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_buttons: dict[OperationMode, QPushButton] = {}

        tab_specs = [
            (OperationMode.REMOVE_WATERMARK, "Remove Watermark"),
            (OperationMode.CHECK_AI, "Check AI Metadata"),
            (OperationMode.REMOVE_AI, "Remove Metadata"),
            (OperationMode.CLONE_METADATA, "Clone Metadata"),
        ]
        for mode, label in tab_specs:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("class", "TabBtn")
            btn.clicked.connect(lambda _checked, m=mode: self._on_mode_changed(m))
            self.tab_group.addButton(btn)
            self.tab_buttons[mode] = btn
            tabs_row.addWidget(btn, 1)

        self.tab_buttons[OperationMode.REMOVE_WATERMARK].setChecked(True)
        main.addLayout(tabs_row)

        # ── Images Card ──────────────────────────────────────────────
        img_card = QFrame()
        img_card.setProperty("class", "Card")
        img_layout = QVBoxLayout(img_card)
        img_layout.setContentsMargins(14, 14, 14, 14)
        img_layout.setSpacing(10)

        self.source_drop = ImageDropZone(
            "Source Image",
            "Drag & drop a PNG, JPEG, or WebP image here",
        )
        self.source_drop.fileSelected.connect(self._on_files_updated)
        img_layout.addWidget(self.source_drop)

        self.target_drop = ImageDropZone(
            "Target Image (receives cloned metadata)",
            "Drag & drop a PNG or JPEG target image here",
        )
        self.target_drop.fileSelected.connect(self._on_files_updated)
        self.target_drop.hide()
        img_layout.addWidget(self.target_drop)

        self.compat_warning = QLabel("")
        self.compat_warning.setProperty("class", "WarningText")
        self.compat_warning.setWordWrap(True)
        self.compat_warning.hide()
        img_layout.addWidget(self.compat_warning)

        main.addWidget(img_card)

        # ── Output Card ──────────────────────────────────────────────
        self.output_card = QFrame()
        self.output_card.setProperty("class", "Card")
        out_layout = QVBoxLayout(self.output_card)
        out_layout.setContentsMargins(14, 12, 14, 12)
        out_layout.setSpacing(8)

        out_header = QHBoxLayout()
        out_title = QLabel("Output File")
        out_title.setProperty("class", "SectionTitle")
        self.overwrite_chk = QCheckBox("Overwrite original file")
        self.overwrite_chk.toggled.connect(self._on_overwrite_toggled)
        out_header.addWidget(out_title)
        out_header.addStretch()
        out_header.addWidget(self.overwrite_chk)
        out_layout.addLayout(out_header)

        out_row = QHBoxLayout()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Auto-named next to source image (e.g. image_cleaned.png)")
        self.output_edit.textChanged.connect(self._update_webp_hint)
        self.output_browse_btn = QPushButton("Save As…")
        self.output_browse_btn.setProperty("class", "SecondaryBtn")
        self.output_browse_btn.clicked.connect(self._browse_output)
        out_row.addWidget(self.output_edit, 1)
        out_row.addWidget(self.output_browse_btn)
        out_layout.addLayout(out_row)

        main.addWidget(self.output_card)

        # ── Mode Options Card ────────────────────────────────────────
        self.options_card = QFrame()
        self.options_card.setProperty("class", "Card")
        opt_layout = QVBoxLayout(self.options_card)
        opt_layout.setContentsMargins(14, 12, 14, 12)
        opt_layout.setSpacing(10)

        # 1) Watermark Removal Options
        self.wm_panel = QWidget()
        wm_layout = QVBoxLayout(self.wm_panel)
        wm_layout.setContentsMargins(0, 0, 0, 0)
        wm_layout.setSpacing(10)

        # Simple primary strength row
        str_row = QHBoxLayout()
        str_lbl = QLabel("Regeneration Strength")
        str_lbl.setProperty("class", "SectionTitle")
        str_hint = QLabel("0.15 recommended for SynthID / Gemini")
        str_hint.setProperty("class", "Muted")
        str_row.addWidget(str_lbl)
        str_row.addStretch()
        str_row.addWidget(str_hint)
        wm_layout.addLayout(str_row)

        slider_row = QHBoxLayout()
        self.strength_slider = QSlider(Qt.Horizontal)
        self.strength_slider.setRange(0, 100)
        self.strength_slider.setValue(15)
        self.strength_spin = QDoubleSpinBox()
        self.strength_spin.setRange(0.0, 1.0)
        self.strength_spin.setSingleStep(0.01)
        self.strength_spin.setDecimals(2)
        self.strength_spin.setValue(0.15)
        self.strength_slider.valueChanged.connect(
            lambda v: self.strength_spin.setValue(v / 100.0)
        )
        self.strength_spin.valueChanged.connect(
            lambda v: self.strength_slider.setValue(round(v * 100))
        )
        slider_row.addWidget(self.strength_slider, 1)
        slider_row.addWidget(self.strength_spin)
        wm_layout.addLayout(slider_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for label, val in (
            ("Low (0.04)", 0.04),
            ("SynthID (0.15)", 0.15),
            ("Medium (0.35)", 0.35),
            ("High (0.70)", 0.70),
        ):
            pb = QPushButton(label)
            pb.setProperty("class", "PresetBtn")
            pb.clicked.connect(lambda _c, x=val: self.strength_spin.setValue(x))
            preset_row.addWidget(pb)
        preset_row.addStretch()

        self.adv_toggle_btn = QPushButton("▸ Advanced Options")
        self.adv_toggle_btn.setProperty("class", "SecondaryBtn")
        self.adv_toggle_btn.setCheckable(True)
        self.adv_toggle_btn.toggled.connect(self._toggle_advanced)
        preset_row.addWidget(self.adv_toggle_btn)
        wm_layout.addLayout(preset_row)

        # Collapsible Advanced Options (all remaining watermark flags)
        self.adv_panel = QWidget()
        adv_layout = QVBoxLayout(self.adv_panel)
        adv_layout.setContentsMargins(0, 6, 0, 0)
        adv_layout.setSpacing(8)

        row_a = QHBoxLayout()
        row_a.addWidget(QLabel("Model Profile:"))
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("default (DreamShaper 8)", "default")
        self.profile_combo.addItem("ctrlregen (ControlNet + DINOv2)", "ctrlregen")
        row_a.addWidget(self.profile_combo, 1)

        row_a.addSpacing(10)
        row_a.addWidget(QLabel("Steps:"))
        self.steps_spin = QSpinBox()
        self.steps_spin.setRange(1, 200)
        self.steps_spin.setValue(50)
        row_a.addWidget(self.steps_spin)

        row_a.addSpacing(10)
        row_a.addWidget(QLabel("Device:"))
        self.device_combo = QComboBox()
        for dev in ("auto", "cuda", "cpu", "mps"):
            self.device_combo.addItem(dev, dev)
        row_a.addWidget(self.device_combo)
        adv_layout.addLayout(row_a)

        row_b = QHBoxLayout()
        row_b.addWidget(QLabel("Custom Model:"))
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("Optional HuggingFace model ID (default: Lykon/dreamshaper-8)")
        row_b.addWidget(self.model_edit, 1)
        adv_layout.addLayout(row_b)

        row_c = QHBoxLayout()
        self.webp_quality_chk = QCheckBox("Lossy WebP Quality:")
        self.webp_quality_chk.toggled.connect(self._update_webp_hint)
        self.webp_quality_spin = QSpinBox()
        self.webp_quality_spin.setRange(0, 100)
        self.webp_quality_spin.setValue(90)
        self.webp_quality_spin.setEnabled(False)
        self.webp_hint_lbl = QLabel("Unchecked = lossless (applies only to .webp output)")
        self.webp_hint_lbl.setProperty("class", "Muted")
        row_c.addWidget(self.webp_quality_chk)
        row_c.addWidget(self.webp_quality_spin)
        row_c.addWidget(self.webp_hint_lbl, 1)
        adv_layout.addLayout(row_c)

        row_d = QHBoxLayout()
        row_d.addWidget(QLabel("HF Token:"))
        self.hf_token_edit = QLineEdit()
        self.hf_token_edit.setEchoMode(QLineEdit.Password)
        self.hf_token_edit.setPlaceholderText("Optional (falls back to HF_TOKEN env var)")
        row_d.addWidget(self.hf_token_edit, 1)
        self.auto_yes_chk = QCheckBox("Auto-confirm model downloads (-y)")
        row_d.addWidget(self.auto_yes_chk)
        adv_layout.addLayout(row_d)

        self.adv_panel.hide()
        wm_layout.addWidget(self.adv_panel)
        opt_layout.addWidget(self.wm_panel)

        # 2) Remove Metadata Option
        self.remove_meta_panel = QWidget()
        rm_layout = QVBoxLayout(self.remove_meta_panel)
        rm_layout.setContentsMargins(0, 0, 0, 0)
        self.remove_all_chk = QCheckBox(
            "Also remove all standard metadata (EXIF / XMP) — keeps only pixel data"
        )
        rm_layout.addWidget(self.remove_all_chk)
        self.remove_meta_panel.hide()
        opt_layout.addWidget(self.remove_meta_panel)

        # 3) Clone Metadata Option
        self.clone_meta_panel = QWidget()
        cl_layout = QVBoxLayout(self.clone_meta_panel)
        cl_layout.setContentsMargins(0, 0, 0, 0)
        self.ai_only_chk = QCheckBox(
            "Clone only AI-generated metadata (exclude standard EXIF / camera metadata)"
        )
        cl_layout.addWidget(self.ai_only_chk)
        self.clone_meta_panel.hide()
        opt_layout.addWidget(self.clone_meta_panel)

        # Common footer options
        common_row = QHBoxLayout()
        self.verbose_chk = QCheckBox("Verbose details (-v)")
        self.log_toggle_btn = QPushButton("▸ Show Log")
        self.log_toggle_btn.setProperty("class", "SecondaryBtn")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.toggled.connect(self._toggle_log)
        common_row.addWidget(self.verbose_chk)
        common_row.addStretch()
        common_row.addWidget(self.log_toggle_btn)
        opt_layout.addLayout(common_row)

        main.addWidget(self.options_card)

        # ── Action & Progress ────────────────────────────────────────
        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.run_btn = QPushButton("Remove Watermark")
        self.run_btn.setProperty("class", "PrimaryBtn")
        self.run_btn.clicked.connect(self._start_run)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("class", "DangerBtn")
        self.cancel_btn.clicked.connect(self._cancel_run)
        self.cancel_btn.hide()
        action_row.addWidget(self.run_btn, 1)
        action_row.addWidget(self.cancel_btn)
        main.addLayout(action_row)

        self.progress_box = QWidget()
        prog_layout = QVBoxLayout(self.progress_box)
        prog_layout.setContentsMargins(0, 0, 0, 0)
        prog_layout.setSpacing(4)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.status_lbl = QLabel("Ready")
        self.status_lbl.setProperty("class", "Muted")
        prog_layout.addWidget(self.progress_bar)
        prog_layout.addWidget(self.status_lbl)
        self.progress_box.hide()
        main.addWidget(self.progress_box)

        # ── Result Card ──────────────────────────────────────────────
        self.result_card = QFrame()
        self.result_card.setProperty("class", "ResultSuccess")
        res_layout = QHBoxLayout(self.result_card)
        res_layout.setContentsMargins(14, 12, 14, 12)
        res_layout.setSpacing(12)

        self.result_thumb = QLabel()
        self.result_thumb.setFixedSize(64, 64)
        self.result_thumb.setAlignment(Qt.AlignCenter)
        self.result_thumb.setStyleSheet(
            "background-color: #101218; border-radius: 8px;"
        )
        self.result_thumb.hide()
        res_layout.addWidget(self.result_thumb)

        res_text_col = QVBoxLayout()
        res_text_col.setSpacing(4)
        self.result_headline = QLabel("")
        self.result_headline.setStyleSheet("font-size: 11pt; font-weight: 700;")
        self.result_detail = QLabel("")
        self.result_detail.setProperty("class", "Muted")
        self.result_detail.setWordWrap(True)
        res_text_col.addWidget(self.result_headline)
        res_text_col.addWidget(self.result_detail)
        res_layout.addLayout(res_text_col, 1)

        res_btn_col = QVBoxLayout()
        res_btn_col.setSpacing(6)
        self.open_file_btn = QPushButton("Open Image")
        self.open_file_btn.setProperty("class", "SecondaryBtn")
        self.open_file_btn.clicked.connect(self._open_output_file)
        self.open_folder_btn = QPushButton("Open Folder")
        self.open_folder_btn.setProperty("class", "SecondaryBtn")
        self.open_folder_btn.clicked.connect(self._open_output_folder)
        res_btn_col.addWidget(self.open_file_btn)
        res_btn_col.addWidget(self.open_folder_btn)
        res_btn_col.addStretch()
        res_layout.addLayout(res_btn_col)

        self.result_card.hide()
        main.addWidget(self.result_card)

        # ── Collapsible Log Viewer ───────────────────────────────────
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(160)
        self.log_view.setStyleSheet(
            "font-family: Consolas, 'Cascadia Mono', monospace; font-size: 8.5pt;"
        )
        self.log_view.hide()
        main.addWidget(self.log_view)

        main.addStretch()

    # ── UI State Transitions ─────────────────────────────────────────

    def _on_mode_changed(self, mode: OperationMode) -> None:
        self._current_mode = mode
        self.result_card.hide()

        is_wm = mode == OperationMode.REMOVE_WATERMARK
        is_check = mode == OperationMode.CHECK_AI
        is_remove_meta = mode == OperationMode.REMOVE_AI
        is_clone = mode == OperationMode.CLONE_METADATA

        self.target_drop.setVisible(is_clone)
        self.output_card.setVisible(not is_check)
        self.wm_panel.setVisible(is_wm)
        self.remove_meta_panel.setVisible(is_remove_meta)
        self.clone_meta_panel.setVisible(is_clone)

        if is_clone:
            self.source_drop.title_lbl.setText("Source Image (metadata donor)")
            self.overwrite_chk.setText("Overwrite target image")
        else:
            self.source_drop.title_lbl.setText("Source Image")
            self.overwrite_chk.setText("Overwrite original file")

        btn_labels = {
            OperationMode.REMOVE_WATERMARK: "Remove Watermark",
            OperationMode.CHECK_AI: "Check AI Metadata",
            OperationMode.REMOVE_AI: "Remove AI Metadata",
            OperationMode.CLONE_METADATA: "Clone Metadata",
        }
        self.run_btn.setText(btn_labels[mode])
        self._suggest_output_path()
        self._validate_inputs()

    def _on_files_updated(self, _path: object) -> None:
        self._suggest_output_path()
        self._validate_inputs()

    def _on_overwrite_toggled(self, checked: bool) -> None:
        self.output_edit.setEnabled(not checked)
        self.output_browse_btn.setEnabled(not checked)
        self._update_webp_hint()
        self._validate_inputs()

    def _toggle_advanced(self, expanded: bool) -> None:
        self.adv_panel.setVisible(expanded)
        self.adv_toggle_btn.setText("▾ Advanced Options" if expanded else "▸ Advanced Options")

    def _toggle_log(self, expanded: bool) -> None:
        self.log_view.setVisible(expanded)
        self.log_toggle_btn.setText("▾ Hide Log" if expanded else "▸ Show Log")

    def _suggest_output_path(self) -> None:
        if self._current_mode == OperationMode.CHECK_AI:
            return
        base = (
            self.target_drop.current_path
            if self._current_mode == OperationMode.CLONE_METADATA
            else self.source_drop.current_path
        )
        if not base:
            self.output_edit.clear()
            self._update_webp_hint()
            return
        suffix_map = {
            OperationMode.REMOVE_WATERMARK: "_cleaned",
            OperationMode.REMOVE_AI: "_noai",
            OperationMode.CLONE_METADATA: "_cloned",
        }
        tag = suffix_map.get(self._current_mode, "_out")
        suggested = base.with_name(f"{base.stem}{tag}{base.suffix}")
        self.output_edit.setText(str(suggested))
        self._update_webp_hint()

    def _effective_output_path(self) -> Path | None:
        if self._current_mode == OperationMode.CHECK_AI:
            return None
        if self.overwrite_chk.isChecked():
            return (
                self.target_drop.current_path
                if self._current_mode == OperationMode.CLONE_METADATA
                else self.source_drop.current_path
            )
        txt = self.output_edit.text().strip()
        return Path(txt) if txt else None

    def _update_webp_hint(self) -> None:
        out = self._effective_output_path()
        is_webp_out = bool(out and out.suffix.lower() == ".webp")
        self.webp_quality_chk.setEnabled(is_webp_out)
        self.webp_quality_spin.setEnabled(is_webp_out and self.webp_quality_chk.isChecked())
        if is_webp_out:
            self.webp_hint_lbl.setText("Unchecked = lossless WebP output")
        else:
            self.webp_hint_lbl.setText("Only applies when output file is .webp")

    def _validate_inputs(self) -> bool:
        warnings: list[str] = []
        src = self.source_drop.current_path
        tgt = self.target_drop.current_path
        out = self._effective_output_path()

        if src and self._current_mode == OperationMode.REMOVE_WATERMARK and self.source_drop.is_animated_webp:
            warnings.append("Animated WebP does not support watermark regeneration (only Check/Remove Metadata).")

        if self._current_mode == OperationMode.CLONE_METADATA:
            if (src and self.source_drop.image_format == "WEBP") or (
                tgt and self.target_drop.image_format == "WEBP"
            ) or (out and out.suffix.lower() == ".webp"):
                warnings.append("WebP metadata cloning is not supported; use PNG or JPEG.")

        if self._current_mode == OperationMode.REMOVE_AI and src and out:
            src_is_webp = self.source_drop.image_format == "WEBP"
            out_is_webp = out.suffix.lower() == ".webp"
            if src_is_webp != out_is_webp:
                warnings.append("WebP metadata cleaning requires both WebP input and .webp output.")

        if warnings:
            self.compat_warning.setText("⚠ " + "  ".join(warnings))
            self.compat_warning.show()
            return False

        self.compat_warning.hide()
        return True

    def _browse_output(self) -> None:
        current = self.output_edit.text().strip()
        start = current or (str(self.source_drop.current_path) if self.source_drop.current_path else "")
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Output Image", start, IMAGE_FILTER)
        if file_path:
            self.output_edit.setText(file_path)

    # ── Execution Flow ───────────────────────────────────────────────

    def _build_config(self) -> RunConfig | None:
        src = self.source_drop.current_path
        if not src or not src.is_file():
            QMessageBox.warning(self, "Missing Image", "Please select a source image first.")
            return None

        tgt = self.target_drop.current_path
        if self._current_mode == OperationMode.CLONE_METADATA and (not tgt or not tgt.is_file()):
            QMessageBox.warning(self, "Missing Target Image", "Please select a target image for metadata cloning.")
            return None

        if not self._validate_inputs():
            QMessageBox.warning(self, "Incompatible Format", self.compat_warning.text())
            return None

        out: Path | None = None
        if self._current_mode != OperationMode.CHECK_AI and not self.overwrite_chk.isChecked():
            out_txt = self.output_edit.text().strip()
            if out_txt:
                out = Path(out_txt)

        webp_quality: int | None = None
        if (
            self._current_mode == OperationMode.REMOVE_WATERMARK
            and self.webp_quality_chk.isEnabled()
            and self.webp_quality_chk.isChecked()
        ):
            webp_quality = self.webp_quality_spin.value()

        return RunConfig(
            mode=self._current_mode,
            source=src,
            target=tgt,
            output=out,
            verbose=self.verbose_chk.isChecked(),
            ai_only=self.ai_only_chk.isChecked(),
            remove_all_metadata=self.remove_all_chk.isChecked(),
            webp_quality=webp_quality,
            strength=round(self.strength_spin.value(), 2),
            steps=self.steps_spin.value(),
            model=self.model_edit.text().strip() or None,
            model_profile=self.profile_combo.currentData(),
            device=self.device_combo.currentData(),
            hf_token=self.hf_token_edit.text().strip() or None,
            yes=self.auto_yes_chk.isChecked(),
        )

    def _set_busy(self, busy: bool) -> None:
        self.run_btn.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.progress_box.setVisible(busy)
        for btn in self.tab_buttons.values():
            btn.setEnabled(not busy)
        if busy:
            self.result_card.hide()
            self.progress_bar.setRange(0, 0)  # indeterminate until percentage arrives
            self.status_lbl.setText("Starting…")

    def _check_noai_on_startup(self) -> None:
        if not is_noai_installed():
            self._start_noai_install()

    def _start_noai_install(self) -> None:
        if self._install_worker is not None:
            return
        self.log_view.clear()
        self._set_busy(True)
        self.status_lbl.setText("noai-watermark not found — installing from GitHub…")

        self._install_thread = QThread()
        self._install_worker = InstallWorker(NOAI_GIT_SPEC)
        self._install_worker.moveToThread(self._install_thread)
        self._install_thread.started.connect(self._install_worker.run)
        self._install_worker.outputLine.connect(self._on_install_output)
        self._install_worker.finished.connect(self._on_install_finished)
        self._install_worker.finished.connect(self._install_thread.quit)
        self._install_thread.finished.connect(self._install_worker.deleteLater)
        self._install_thread.finished.connect(self._install_thread.deleteLater)
        self._install_thread.start()

    def _on_install_output(self, line: str) -> None:
        self.log_view.appendPlainText(line)
        short = line if len(line) <= 90 else line[:87] + "…"
        self.status_lbl.setText(f"Installing noai-watermark: {short}")

    def _on_install_finished(self, success: bool, message: str) -> None:
        self._set_busy(False)
        self._install_worker = None
        if success:
            self._show_result_card(
                style="ResultSuccess",
                headline="noai-watermark Installed",
                detail="Successfully installed noai-watermark. Ready to use!",
                output_path=None,
            )
        else:
            self._show_result_card(
                style="ResultError",
                headline="Setup Failed",
                detail=f"Could not install noai-watermark automatically.\n{message}",
                output_path=None,
            )

    def _start_run(self) -> None:
        if not is_noai_installed():
            reply = QMessageBox.question(
                self,
                "Install noai-watermark",
                "noai-watermark is not installed yet. Install it from GitHub now?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Yes,
            )
            if reply == QMessageBox.Yes:
                self._start_noai_install()
            return

        config = self._build_config()
        if config is None:
            return

        self.log_view.clear()
        self._last_output_path = None
        self._set_busy(True)

        # For watermark removal without -y, pre-check whether HuggingFace models
        # need downloading so we can confirm cleanly in a GUI dialog instead of stdin.
        if config.mode == OperationMode.REMOVE_WATERMARK and not config.yes:
            self.status_lbl.setText("Checking cached models…")
            self._dl_thread = QThread()
            self._dl_worker = DownloadCheckWorker(config)
            self._dl_worker.moveToThread(self._dl_thread)
            self._dl_thread.started.connect(self._dl_worker.run)
            self._dl_worker.finished.connect(self._on_download_check_done)
            self._dl_worker.finished.connect(self._dl_thread.quit)
            self._dl_thread.finished.connect(self._dl_worker.deleteLater)
            self._dl_thread.finished.connect(self._dl_thread.deleteLater)
            self._dl_thread.start()
            return

        self._launch_worker(config, force_yes=config.yes)

    def _on_download_check_done(self, config: RunConfig, pending_or_err: object) -> None:
        if isinstance(pending_or_err, list) and pending_or_err:
            lines = []
            total_gb = 0.0
            has_sizes = False
            for mid, sz in pending_or_err:
                if sz is not None:
                    has_sizes = True
                    total_gb += sz
                    lines.append(f"• {mid} ({sz:.1f} GB)")
                else:
                    lines.append(f"• {mid}")

            size_hdr = f" (~{total_gb:.1f} GB total)" if has_sizes else ""
            msg = (
                f"The following model weights need to be downloaded{size_hdr}:\n\n"
                + "\n".join(lines)
                + "\n\nModels are cached locally after the first download. Download now?"
            )
            reply = QMessageBox.question(
                self,
                "Download Model Weights",
                msg,
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Yes,
            )
            if reply != QMessageBox.Yes:
                self._set_busy(False)
                return

        # Always pass -y to the subprocess so stdin is never prompted
        self._launch_worker(config, force_yes=True)

    def _launch_worker(self, config: RunConfig, *, force_yes: bool) -> None:
        self._thread = QThread()
        self._worker = ProcessWorker(config, force_yes=force_yes)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.outputLine.connect(self._on_worker_output)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _cancel_run(self) -> None:
        if self._install_worker is not None:
            self.status_lbl.setText("Cancelling installation…")
            self._install_worker.cancel()
        if self._worker is not None:
            self.status_lbl.setText("Cancelling…")
            self._worker.cancel()

    def _on_worker_output(self, line: str, pct: object, status: object) -> None:
        if line and not (line.startswith(("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")) and "Processing" in line):
            self.log_view.appendPlainText(line)
        if isinstance(pct, int):
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
        if isinstance(status, str) and status:
            self.status_lbl.setText(status)

    def _on_worker_finished(self, result_or_err: object) -> None:
        self._set_busy(False)
        self._worker = None

        if isinstance(result_or_err, Exception):
            self._show_result_card(
                style="ResultError",
                headline="Unexpected Error",
                detail=str(result_or_err),
                output_path=None,
            )
            return

        assert isinstance(result_or_err, RunResult)
        res = result_or_err

        if res.mode == OperationMode.CHECK_AI:
            if res.ai_detected is True:
                style = "ResultWarn"
            elif res.ai_detected is False:
                style = "ResultSuccess"
            else:
                style = "ResultError"
        elif res.success and res.inspection_incomplete:
            style = "ResultWarn"
        elif res.success:
            style = "ResultSuccess"
        else:
            style = "ResultError"

        self._show_result_card(
            style=style,
            headline=res.headline,
            detail=res.detail,
            output_path=res.output_path,
        )

    def _show_result_card(
        self,
        *,
        style: str,
        headline: str,
        detail: str,
        output_path: Path | None,
    ) -> None:
        self.result_card.setProperty("class", style)
        self.result_card.style().unpolish(self.result_card)
        self.result_card.style().polish(self.result_card)

        self.result_headline.setText(headline)
        self.result_detail.setText(detail)
        self._last_output_path = output_path if (output_path and output_path.exists()) else None

        if self._last_output_path is not None:
            pix = QPixmap(str(self._last_output_path))
            if not pix.isNull():
                self.result_thumb.setPixmap(
                    pix.scaled(60, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                self.result_thumb.show()
            else:
                self.result_thumb.hide()
            self.open_file_btn.show()
            self.open_folder_btn.show()
        else:
            self.result_thumb.hide()
            self.open_file_btn.hide()
            self.open_folder_btn.hide()

        self.result_card.show()

    def _open_output_file(self) -> None:
        if self._last_output_path and self._last_output_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_path)))

    def _open_output_folder(self) -> None:
        if self._last_output_path and self._last_output_path.exists():
            if sys.platform == "win32":
                subprocess.Popen(
                    ["explorer", "/select,", str(self._last_output_path)],
                    **_silent_subprocess_kwargs(),
                )
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_path.parent)))

    def closeEvent(self, event) -> None:  # noqa: ANN001
        if self._install_worker is not None:
            self._install_worker.cancel()
        if self._install_thread is not None and self._install_thread.isRunning():
            self._install_thread.quit()
            self._install_thread.wait(2000)
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(2000)
        if self._dl_thread is not None and self._dl_thread.isRunning():
            self._dl_thread.quit()
            self._dl_thread.wait(2000)
        super().closeEvent(event)


def main() -> int:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("NoSynth")
    win = NoSynthWindow()
    win.show()
    return app.exec_()
