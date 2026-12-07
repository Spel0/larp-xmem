#!/usr/bin/env python3
"""GUI launcher for larp-xmem on Linux (AMD RDNA / Proton).

Styled after the Vice-xmem dark neon launcher, adapted cleanly for larp-xmem's
env vars and CLI (`~/.config/larp/linux.env` shared with `./linux/run.sh`).
Supports `--selftest` for headless CI validation.
"""
from __future__ import annotations

import os
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCH_ROOT = Path(os.environ.get("LARP_LAUNCH_ROOT", str(HERE.parent.parent))).resolve()
CONFIG_PATH = Path(
    os.environ.get("LARP_ENV_FILE", str(Path.home() / ".config/larp/linux.env"))
).expanduser()

RESOLUTIONS = ["3440x1440", "2560x1440", "1920x1080", "3840x2160", "5120x1440", "1664x936"]
UPSCALERS = ["fsr", "dlss", "none"]
SCALES = ["quality", "balanced", "performance", "native"]
FG_MODES = ["2x", "off"]
CORE_MODES = ["spread", "auto", "ccd"]
FRAME_CAPS = ["uncapped", "24", "30", "40", "48", "60"]
TEX_DETAILS = ["full", "1 level down", "2 levels down"]
STREAM_BUDGETS = ["auto", "4096", "6144", "8192", "10240"]

ACCENT = "#ff5c8a"
ACCENT2 = "#ffa14d"

STYLE = """
* { font-family: "Inter", "Noto Sans", sans-serif; font-size: 10pt; color: #eef0f3; }
QDialog, QMessageBox { background-color: #17151e; color: #eef0f3; }
QDialog QLabel, QMessageBox QLabel { background: transparent; color: #eef0f3; }
QDialog QPushButton, QMessageBox QPushButton { background: #302835; color: #f5eef4; border: 1px solid #665465;
    border-radius: 4px; padding: 7px 18px; min-width: 60px; }
QDialog QPushButton:hover, QMessageBox QPushButton:hover { background: #493246; border-color: #ff68b2; }
QLabel#wordmark { font-size: 20pt; font-weight: 800; font-style: italic; letter-spacing: 2px; color: #ff68b2; }
QLabel#wordmarksub { font-size: 8pt; font-weight: 600; letter-spacing: 3px; color: rgba(212,218,241,0.58); }
QPushButton#nav { background: transparent; border: none; border-bottom: 2px solid transparent; padding: 8px 2px;
    margin: 0 12px; color: rgba(255,255,255,0.66); font-size: 10pt; font-weight: 600; letter-spacing: 1px; }
QPushButton#nav:hover { color: #ffffff; }
QPushButton#nav:checked { color: #ffffff; border-bottom: 2px solid """ + ACCENT + """; }
QLabel#herotitle { font-size: 30pt; font-weight: 800; color: #ffffff; }
QLabel#herosub { font-size: 11pt; color: rgba(255,255,255,0.75); }
QLabel#pagetitle { font-size: 20pt; font-weight: 700; color: #ffffff; }
QLabel#pagesub { color: rgba(255,255,255,0.65); }
QLabel#group { font-size: 8.5pt; font-weight: 700; color: rgba(255,255,255,0.55); letter-spacing: 2px; }
QLabel#rowtitle { font-size: 10.5pt; color: #f1f2f4; font-weight: 500; }
QLabel#rowdesc { font-size: 9pt; color: rgba(255,255,255,0.55); }
QFrame#rows { background: rgba(14,15,20,0.82); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; }
QFrame#divider { background: rgba(255,255,255,0.07); max-height: 1px; min-height: 1px; border: none; }
QComboBox, QLineEdit { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.14); border-radius: 4px;
    padding: 6px 10px; min-height: 22px; min-width: 180px; }
QComboBox:hover, QLineEdit:hover { border-color: rgba(255,255,255,0.32); }
QComboBox:focus, QLineEdit:focus { border-color: """ + ACCENT + """; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #17181e; border: 1px solid #2c2e37; selection-background-color: #3a2230;
    outline: none; padding: 4px; }
QPushButton#ghost { background: rgba(10,10,14,0.55); border: 1px solid rgba(255,255,255,0.22); border-radius: 4px;
    padding: 9px 20px; color: #eef0f3; font-weight: 600; }
QPushButton#ghost:hover { border-color: rgba(255,255,255,0.55); background: rgba(255,255,255,0.07); }
QPushButton#ghost:disabled { color: rgba(255,255,255,0.3); border-color: rgba(255,255,255,0.1); }
QPushButton#play { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 """ + ACCENT + """, stop:1 """ + ACCENT2 + """);
    color: #1a0a10; border: none; border-radius: 4px; font-size: 15pt; font-weight: 800; letter-spacing: 4px; padding: 14px 64px; }
QPushButton#play:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff7aa0, stop:1 #ffb56e); }
QPushButton#play:disabled { background: rgba(255,255,255,0.12); color: rgba(255,255,255,0.4); }
QLabel#status { color: rgba(255,255,255,0.72); }
QLabel#chip { background: rgba(14,15,20,0.75); border: 1px solid rgba(255,255,255,0.16); border-radius: 4px;
    padding: 5px 12px; color: #f1f2f4; font-size: 9pt; font-weight: 600; }
QPlainTextEdit { background: rgba(8,8,11,0.88); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px;
    font-family: "JetBrains Mono", "Noto Sans Mono", monospace; font-size: 9pt; color: #c8ccd2; padding: 8px; }
QScrollArea, QScrollArea > QWidget > QWidget { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.2); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QStackedWidget, QWidget#page { background: transparent; }
"""


@dataclass
class LauncherConfig:
    larp_home: str = str(Path.home() / ".local/share/larp")
    game_exe: str = ""
    proton_path: str = ""
    resolution: str = "3440x1440"
    upscaler: str = "fsr"
    upscaler_scale: str = "quality"
    frame_gen: str = "2x"
    frame_generator: str = "fsr"
    cores: str = "spread"
    async_compute: bool = True
    recomp: bool = True
    radv_transfer_queue: bool = True
    frame_rate: str = "uncapped"
    texture_detail: str = "full"
    stream_budget: str = "auto"
    extra: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "LauncherConfig":
        cfg = cls()
        if not path.is_file():
            return cfg
        raw: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[7:].strip()
            key, val = s.split("=", 1)
            key = key.strip()
            val = val.strip()
            try:
                parts = shlex.split(val)
                val = parts[0] if parts else ""
            except ValueError:
                val = val.strip('"').strip("'")
            raw[key] = val

        cfg.larp_home = raw.pop("LARP_HOME", cfg.larp_home)
        cfg.game_exe = raw.pop("LARP_GAME_EXE", cfg.game_exe)
        cfg.proton_path = raw.pop("PROTONPATH", cfg.proton_path)
        cfg.resolution = raw.pop("LARP_RESOLUTION", cfg.resolution)
        cfg.upscaler = raw.pop("LARP_UPSCALER", cfg.upscaler)
        cfg.upscaler_scale = raw.pop("LARP_UPSCALER_SCALE", cfg.upscaler_scale)
        cfg.frame_gen = raw.pop("LARP_FRAME_GENERATION", cfg.frame_gen)
        cfg.frame_generator = raw.pop("LARP_FRAME_GENERATOR", cfg.frame_generator)
        cfg.cores = raw.pop("LARP_CORES", cfg.cores)
        cfg.async_compute = raw.pop("LARP_ASYNC_COMPUTE", "1") in ("1", "true", "on", "yes")
        cfg.recomp = raw.pop("LARP_RECOMP", "1") in ("1", "true", "on", "yes")
        cfg.radv_transfer_queue = raw.pop("LARP_RADV_TRANSFER_QUEUE", "1") in ("1", "true", "on", "yes")
        cfg.frame_rate = raw.pop("LARP_FRAME_RATE", "") or "uncapped"
        cfg.texture_detail = raw.pop("LARP_TEXTURE_DETAIL", "") or "full"
        cfg.stream_budget = raw.pop("LARP_STREAM_BUDGET", "") or "auto"
        cfg.extra = raw
        return cfg

    def to_env_dict(self) -> dict[str, str]:
        env = dict(self.extra)
        env["LARP_HOME"] = self.larp_home
        if self.game_exe:
            env["LARP_GAME_EXE"] = self.game_exe
        if self.proton_path:
            env["PROTONPATH"] = self.proton_path
        env["LARP_RESOLUTION"] = self.resolution
        env["LARP_UPSCALER"] = self.upscaler
        env["LARP_UPSCALER_SCALE"] = self.upscaler_scale
        env["LARP_FRAME_GENERATION"] = self.frame_gen
        env["LARP_FRAME_GENERATOR"] = self.frame_generator
        if self.cores != "auto":
            env["LARP_CORES"] = self.cores
        else:
            env.pop("LARP_CORES", None)
        env["LARP_ASYNC_COMPUTE"] = "1" if self.async_compute else "0"
        env["LARP_RECOMP"] = "1" if self.recomp else "0"
        env["LARP_RADV_TRANSFER_QUEUE"] = "1" if self.radv_transfer_queue else "0"
        if self.frame_rate and self.frame_rate != "uncapped":
            env["LARP_FRAME_RATE"] = self.frame_rate
        else:
            env.pop("LARP_FRAME_RATE", None)
        if self.texture_detail and self.texture_detail != "full":
            env["LARP_TEXTURE_DETAIL"] = self.texture_detail
        else:
            env.pop("LARP_TEXTURE_DETAIL", None)
        if self.stream_budget and self.stream_budget != "auto":
            env["LARP_STREAM_BUDGET"] = self.stream_budget
        else:
            env.pop("LARP_STREAM_BUDGET", None)
        env.setdefault("WINEDEBUG", "-all")
        env.setdefault("VKD3D_DEBUG", "none")
        env.setdefault("VKD3D_SHADER_DEBUG", "none")
        env.setdefault("GLIBC_TUNABLES", "glibc.pthread.rseq=0")
        env.setdefault("DISABLE_LSFGVK", "1")
        return env

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Managed by larp-xmem launcher (shared with ./linux/run.sh)"]
        for k, v in self.to_env_dict().items():
            lines.append(f'{k}="{v}"')
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_selftest() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "linux.env"
        cfg = LauncherConfig(
            larp_home=td,
            game_exe="/tmp/game.exe",
            resolution="3440x1440",
            frame_rate="30",
            stream_budget="6144",
            texture_detail="1 level down",
        )
        cfg.save(p)
        loaded = LauncherConfig.load(p)
        assert loaded.resolution == "3440x1440"
        assert loaded.frame_rate == "30"
        assert loaded.stream_budget == "6144"
        assert loaded.texture_detail == "1 level down"
        assert loaded.async_compute is True
        assert loaded.recomp is True
        assert loaded.cores == "spread"
    print("larp_launcher selftest: OK")
    return 0


def run_gui() -> int:
    from PySide6.QtCore import QProcess, QRectF, QSize, Qt
    from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QRadialGradient
    from PySide6.QtWidgets import (
        QAbstractButton,
        QApplication,
        QButtonGroup,
        QComboBox,
        QFileDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )

    class Backdrop(QWidget):
        """Dark midnight backdrop with subtle Miami-neon pink/amber radial glow."""

        def paintEvent(self, _event: object) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            w, h = self.width(), self.height()
            bg = QLinearGradient(0, 0, w, h)
            bg.setColorAt(0.0, QColor("#0d0b14"))
            bg.setColorAt(0.55, QColor("#100e18"))
            bg.setColorAt(1.0, QColor("#09090e"))
            p.fillRect(self.rect(), bg)

            g1 = QRadialGradient(w * 0.14, h * 0.12, max(w, h) * 0.55)
            g1.setColorAt(0.0, QColor(255, 92, 138, 42))
            g1.setColorAt(1.0, QColor(255, 92, 138, 0))
            p.fillRect(self.rect(), g1)

            g2 = QRadialGradient(w * 0.88, h * 0.85, max(w, h) * 0.5)
            g2.setColorAt(0.0, QColor(255, 161, 77, 32))
            g2.setColorAt(1.0, QColor(255, 161, 77, 0))
            p.fillRect(self.rect(), g2)

    class Toggle(QAbstractButton):
        """Pill toggle switch matching Vice-xmem."""

        def __init__(self, checked: bool = False) -> None:
            super().__init__()
            self.setCheckable(True)
            self.setChecked(checked)
            self.setCursor(Qt.PointingHandCursor)

        def sizeHint(self) -> QSize:
            return QSize(42, 22)

        def paintEvent(self, _event: object) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            on = self.isChecked()
            track = QColor(ACCENT) if on else QColor("#3a3f47")
            if not self.isEnabled():
                track = QColor("#2a2e34")
            p.setPen(Qt.NoPen)
            p.setBrush(track)
            p.drawRoundedRect(QRectF(0, 2, 42, 18), 9, 9)
            p.setBrush(QColor("#ffffff" if self.isEnabled() else "#6b7079"))
            p.drawEllipse(QRectF(24 if on else 2, 4, 14, 14))

    def label(text: str, name: str, wrap: bool = False) -> QLabel:
        l = QLabel(text)
        l.setObjectName(name)
        l.setWordWrap(wrap)
        return l

    class Rows(QFrame):
        """Frosted settings card: title & description left, control right."""

        def __init__(self) -> None:
            super().__init__()
            self.setObjectName("rows")
            self.box = QVBoxLayout(self)
            self.box.setContentsMargins(0, 0, 0, 0)
            self.box.setSpacing(0)
            self.count = 0

        def add(self, title: str, desc: str, control: QWidget) -> QWidget:
            if self.count:
                d = QFrame()
                d.setObjectName("divider")
                self.box.addWidget(d)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(18, 12, 18, 12)
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(label(title, "rowtitle"))
            if desc:
                text.addWidget(label(desc, "rowdesc", True))
            h.addLayout(text, 1)
            h.addSpacing(24)
            h.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
            self.box.addWidget(row)
            self.count += 1
            return row

    def make_page(title: str, subtitle: str) -> tuple[QScrollArea, QVBoxLayout]:
        inner = QWidget()
        inner.setObjectName("page")
        inner.setMaximumWidth(920)
        v = QVBoxLayout(inner)
        v.setContentsMargins(48, 24, 48, 30)
        v.setSpacing(8)
        v.addWidget(label(title, "pagetitle"))
        v.addWidget(label(subtitle, "pagesub", True))
        v.addSpacing(12)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        return area, v

    def group(v: QVBoxLayout, name: str) -> Rows:
        v.addSpacing(8)
        v.addWidget(label(name.upper(), "group"))
        v.addSpacing(2)
        rows = Rows()
        v.addWidget(rows)
        return rows

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.version = os.environ.get("LARP_VERSION", "dev")
            self.setWindowTitle(f"larp-xmem ({self.version})")
            self.resize(980, 680)
            icon_path = HERE / "larp-xmem.svg"
            if icon_path.is_file():
                self.setWindowIcon(QIcon(str(icon_path)))

            self.cfg = LauncherConfig.load(CONFIG_PATH)
            self.proc: QProcess | None = None

            bg = Backdrop()
            self.setCentralWidget(bg)
            root = QVBoxLayout(bg)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)

            # Top navigation bar
            topbar = QWidget()
            top = QHBoxLayout(topbar)
            top.setContentsMargins(36, 18, 36, 12)
            brand = QVBoxLayout()
            brand.setSpacing(0)
            brand.addWidget(label("LARP XMEM", "wordmark"))
            brand.addWidget(label(f"LINUX RDNA  •  {self.version}", "wordmarksub"))
            top.addLayout(brand)
            top.addSpacing(32)

            self.nav_group = QButtonGroup(self)
            self.nav_group.setExclusive(True)
            self.stack = QStackedWidget()
            for idx, name in enumerate(["PLAY", "GRAPHICS", "PERFORMANCE", "PATHS & LOGS"]):
                btn = QPushButton(name)
                btn.setObjectName("nav")
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                if idx == 0:
                    btn.setChecked(True)
                btn.clicked.connect(lambda _c, i=idx: self.stack.setCurrentIndex(i))
                self.nav_group.addButton(btn, idx)
                top.addWidget(btn)
            top.addStretch(1)
            root.addWidget(topbar)

            div = QFrame()
            div.setObjectName("divider")
            root.addWidget(div)
            root.addWidget(self.stack, 1)

            # Page 0: Hero Play
            hero = QWidget()
            hero.setObjectName("page")
            hv = QVBoxLayout(hero)
            hv.setContentsMargins(56, 48, 56, 40)
            hv.setSpacing(14)
            hv.addStretch(1)
            hv.addWidget(label("Ready to play", "herotitle"))
            hv.addWidget(label("Zero-glitch visuals with RDNA 4 & single-CCD SMT performance tuning.", "herosub", True))

            self.chips_row = QHBoxLayout()
            self.chips_row.setSpacing(8)
            hv.addLayout(self.chips_row)
            hv.addSpacing(14)

            actions = QHBoxLayout()
            actions.setSpacing(12)
            self.play_btn = QPushButton("PLAY")
            self.play_btn.setObjectName("play")
            self.play_btn.setCursor(Qt.PointingHandCursor)
            self.play_btn.clicked.connect(self._launch)
            self.stop_btn = QPushButton("Stop")
            self.stop_btn.setObjectName("ghost")
            self.stop_btn.setEnabled(False)
            self.stop_btn.clicked.connect(self._stop)
            self.setup_btn = QPushButton("Run Setup")
            self.setup_btn.setObjectName("ghost")
            self.setup_btn.clicked.connect(self._run_setup)
            actions.addWidget(self.play_btn)
            actions.addWidget(self.stop_btn)
            actions.addWidget(self.setup_btn)
            actions.addStretch(1)
            hv.addLayout(actions)

            self.status_lbl = label(f"Config: {CONFIG_PATH}", "status")
            hv.addWidget(self.status_lbl)
            hv.addStretch(2)
            self.stack.addWidget(hero)

            # Page 1: Graphics & VRAM
            gfx_area, gv = make_page("Graphics & VRAM", "Display output, FSR/DLSS scaling, frame pacing, and VRAM budget.")
            g_disp = group(gv, "Display & Upscaling")
            self.res_cb = QComboBox()
            self.res_cb.setEditable(True)
            self.res_cb.addItems(RESOLUTIONS)
            self.res_cb.setCurrentText(self.cfg.resolution)
            self.res_cb.currentTextChanged.connect(self._sync_chips)
            g_disp.add("Resolution", "Supports native 21:9 (3440x1440) and 32:9 (5120x1440) ultrawide.", self.res_cb)

            self.up_cb = QComboBox()
            self.up_cb.addItems(UPSCALERS)
            self.up_cb.setCurrentText(self.cfg.upscaler)
            self.up_cb.currentTextChanged.connect(self._sync_chips)
            g_disp.add("Upscaler", "FSR 4 recommended on AMD RDNA.", self.up_cb)

            self.scale_cb = QComboBox()
            self.scale_cb.addItems(SCALES)
            self.scale_cb.setCurrentText(self.cfg.upscaler_scale)
            self.scale_cb.currentTextChanged.connect(self._sync_chips)
            g_disp.add("Upscaler Quality", "Quality for sharpest image; Balanced for +20% GPU headroom.", self.scale_cb)

            self.fg_cb = QComboBox()
            self.fg_cb.addItems(FG_MODES)
            self.fg_cb.setCurrentText(self.cfg.frame_gen)
            self.fg_cb.currentTextChanged.connect(self._sync_chips)
            g_disp.add("Frame Generation", "2x FSR/DLSS frame generation (doubles displayed smoothness).", self.fg_cb)

            g_pace = group(gv, "Frame Pacing & VRAM Control")
            self.cap_cb = QComboBox()
            self.cap_cb.setEditable(True)
            self.cap_cb.addItems(FRAME_CAPS)
            self.cap_cb.setCurrentText(self.cfg.frame_rate)
            self.cap_cb.currentTextChanged.connect(self._sync_chips)
            g_pace.add("Frame Rate Cap", "Lock just below average real FPS (e.g. 24 or 30) for a flat frame-time graph.", self.cap_cb)

            self.tex_cb = QComboBox()
            self.tex_cb.addItems(TEX_DETAILS)
            self.tex_cb.setCurrentText(self.cfg.texture_detail)
            g_pace.add("Texture Detail", "Lower by 1 level to save 1.5–3 GB VRAM on tighter GPUs.", self.tex_cb)

            self.budget_cb = QComboBox()
            self.budget_cb.setEditable(True)
            self.budget_cb.addItems(STREAM_BUDGETS)
            self.budget_cb.setCurrentText(self.cfg.stream_budget)
            g_pace.add("Stream Budget (MB)", "Caps streamed texture VRAM via --stream-budget.", self.budget_cb)
            gv.addStretch(1)
            self.stack.addWidget(gfx_area)

            # Page 2: Performance
            perf_area, pv = make_page("Performance", "CPU scheduling, async compute, and native recompilation switches.")
            p_cpu = group(pv, "CPU & Scheduling")
            self.cores_cb = QComboBox()
            self.cores_cb.addItems(CORE_MODES)
            self.cores_cb.setCurrentText(self.cfg.cores)
            self.cores_cb.currentTextChanged.connect(self._sync_chips)
            p_cpu.add("CPU Affinity (LARP_CORES)", "Use 'spread' on single-CCD SMT CPUs to keep hot threads off SMT siblings.", self.cores_cb)

            self.recomp_chk = Toggle(self.cfg.recomp)
            self.recomp_chk.toggled.connect(self._sync_chips)
            p_cpu.add("Surgical Native Recompilation", "Replaces 52 hot CPU title functions with native AVX2/Rust (LARP_RECOMP=1).", self.recomp_chk)

            p_gpu = group(pv, "GPU & RADV")
            self.async_chk = Toggle(self.cfg.async_compute)
            self.async_chk.toggled.connect(self._sync_chips)
            p_gpu.add("Async Compute Queue", "Routes eligible compute lists to the host D3D12 compute queue (LARP_ASYNC_COMPUTE=1).", self.async_chk)

            self.xfer_chk = Toggle(self.cfg.radv_transfer_queue)
            p_gpu.add("RADV Transfer Queue", "Enables dedicated SDMA copy queue on AMD RADV (LARP_RADV_TRANSFER_QUEUE=1).", self.xfer_chk)
            pv.addStretch(1)
            self.stack.addWidget(perf_area)

            # Page 3: Paths & Logs
            log_area, lv = make_page("Paths & Logs", "Executable locations (saved to ~/.config/larp/linux.env) and live output.")
            p_paths = group(lv, "Locations")

            game_wrap = QWidget()
            gh = QHBoxLayout(game_wrap)
            gh.setContentsMargins(0, 0, 0, 0)
            self.game_edit = QLineEdit(self.cfg.game_exe)
            self.game_edit.setMinimumWidth(300)
            browse_btn = QPushButton("Browse…")
            browse_btn.setObjectName("ghost")
            browse_btn.clicked.connect(self._browse_game)
            gh.addWidget(self.game_edit)
            gh.addWidget(browse_btn)
            p_paths.add("Game Executable", "Path to your Xbox Series title executable.", game_wrap)

            self.home_edit = QLineEdit(self.cfg.larp_home)
            self.home_edit.setMinimumWidth(360)
            p_paths.add("Runtime Home (LARP_HOME)", "Prefix, shader cache, and play.log folder.", self.home_edit)

            self.proton_edit = QLineEdit(self.cfg.proton_path)
            self.proton_edit.setMinimumWidth(360)
            p_paths.add("Proton Path (PROTONPATH)", "Leave blank to auto-detect, or point to Proton-CachyOS / GE-Proton.", self.proton_edit)

            save_row = QHBoxLayout()
            save_btn = QPushButton("Save Settings")
            save_btn.setObjectName("ghost")
            save_btn.clicked.connect(self._save_only)
            save_row.addWidget(save_btn)
            save_row.addStretch(1)
            lv.addLayout(save_row)

            lv.addSpacing(8)
            lv.addWidget(label("LIVE OUTPUT", "group"))
            self.log_view = QPlainTextEdit()
            self.log_view.setReadOnly(True)
            self.log_view.setMinimumHeight(200)
            self.log_view.setMaximumBlockCount(1500)
            lv.addWidget(self.log_view, 1)
            self.stack.addWidget(log_area)

            self._sync_chips()

        def _sync_chips(self) -> None:
            while self.chips_row.count():
                item = self.chips_row.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            chips = [
                self.res_cb.currentText().strip(),
                f"{self.up_cb.currentText().upper()} {self.scale_cb.currentText()}",
                f"FG {self.fg_cb.currentText()}",
                f"Cores: {self.cores_cb.currentText()}",
            ]
            if self.cap_cb.currentText().strip() not in ("", "uncapped"):
                chips.append(f"Cap {self.cap_cb.currentText().strip()} fps")
            if self.async_chk.isChecked():
                chips.append("Async Compute")
            if self.recomp_chk.isChecked():
                chips.append("Recomp")
            for text in chips:
                self.chips_row.addWidget(label(text, "chip"))
            self.chips_row.addStretch(1)

        def _browse_game(self) -> None:
            path, _ = QFileDialog.getOpenFileName(self, "Select Game Executable", "", "Executables (*.exe);;All Files (*)")
            if path:
                self.game_edit.setText(path)

        def _collect_cfg(self) -> LauncherConfig:
            self.cfg.game_exe = self.game_edit.text().strip()
            self.cfg.larp_home = self.home_edit.text().strip()
            self.cfg.proton_path = self.proton_edit.text().strip()
            self.cfg.resolution = self.res_cb.currentText().strip()
            self.cfg.upscaler = self.up_cb.currentText().strip()
            self.cfg.upscaler_scale = self.scale_cb.currentText().strip()
            self.cfg.frame_gen = self.fg_cb.currentText().strip()
            self.cfg.frame_generator = "dlss" if self.cfg.upscaler == "dlss" else "fsr"
            self.cfg.frame_rate = self.cap_cb.currentText().strip()
            self.cfg.texture_detail = self.tex_cb.currentText().strip()
            self.cfg.stream_budget = self.budget_cb.currentText().strip()
            self.cfg.cores = self.cores_cb.currentText().strip()
            self.cfg.async_compute = self.async_chk.isChecked()
            self.cfg.recomp = self.recomp_chk.isChecked()
            self.cfg.radv_transfer_queue = self.xfer_chk.isChecked()
            return self.cfg

        def _save_only(self) -> None:
            self._collect_cfg().save(CONFIG_PATH)
            self.status_lbl.setText(f"Saved settings to {CONFIG_PATH}")
            self.log_view.appendPlainText(f"Saved settings to {CONFIG_PATH}")

        def _start_script(self, script: Path, args: list[str]) -> None:
            if not script.is_file():
                QMessageBox.critical(self, "Missing script", f"Could not find {script}")
                return
            cfg = self._collect_cfg()
            cfg.save(CONFIG_PATH)
            env = os.environ.copy()
            env.update(cfg.to_env_dict())
            self.proc = QProcess(self)
            self.proc.setProcessChannelMode(QProcess.MergedChannels)
            qenv = self.proc.processEnvironment()
            for k, v in env.items():
                qenv.insert(k, v)
            self.proc.setProcessEnvironment(qenv)
            self.proc.setWorkingDirectory(str(LAUNCH_ROOT))
            self.proc.readyReadStandardOutput.connect(self._on_output)
            self.proc.finished.connect(self._on_finished)
            self.play_btn.setEnabled(False)
            self.setup_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            self.status_lbl.setText(f"Running {script.name}…")
            self.log_view.appendPlainText(f"Running: {script} {' '.join(args)}")
            self.proc.start(str(script), args)

        def _launch(self) -> None:
            args: list[str] = []
            budget = self.budget_cb.currentText().strip()
            if budget and budget != "auto" and budget.isdigit():
                args.extend(["--", "--stream-budget", budget])
            self._start_script(LAUNCH_ROOT / "linux/run.sh", args)

        def _run_setup(self) -> None:
            self._start_script(LAUNCH_ROOT / "linux/setup.sh", [])

        def _stop(self) -> None:
            if self.proc and self.proc.state() != QProcess.NotRunning:
                self.proc.terminate()
                self.status_lbl.setText("Stopping…")
                self.log_view.appendPlainText("Sent terminate signal…")

        def _on_output(self) -> None:
            if self.proc:
                data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", errors="replace")
                if data:
                    self.log_view.appendPlainText(data.rstrip())

        def _on_finished(self, code: int) -> None:
            self.status_lbl.setText(f"Exited with code {code}")
            self.log_view.appendPlainText(f"Process exited with code {code}")
            self.play_btn.setEnabled(True)
            self.setup_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)

    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    win = MainWindow()
    win.show()
    return app.exec()


def main() -> int:
    if "--selftest" in sys.argv:
        return run_selftest()
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
