#!/usr/bin/env python3
"""GUI launcher for larp-xmem on Linux (AMD RDNA / Proton).

Reads and writes ~/.config/larp/linux.env so GUI and CLI (`./linux/run.sh`)
always stay in sync. Supports `--selftest` for headless CI validation.
"""
from __future__ import annotations

import os
import shlex
import subprocess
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
    from PySide6.QtCore import QProcess, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QFileDialog,
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            version = os.environ.get("LARP_VERSION", "dev")
            self.setWindowTitle(f"larp-xmem Launcher ({version})")
            self.resize(760, 680)
            icon_path = HERE / "larp-xmem.svg"
            if icon_path.is_file():
                self.setWindowIcon(QIcon(str(icon_path)))

            self.cfg = LauncherConfig.load(CONFIG_PATH)
            self.proc: QProcess | None = None

            root = QWidget()
            self.setCentralWidget(root)
            layout = QVBoxLayout(root)

            header = QLabel("<b>larp-xmem</b> — Linux AMD RDNA Compatibility Launcher")
            header.setTextFormat(Qt.RichText)
            layout.addWidget(header)

            paths_box = QGroupBox("Paths")
            paths_form = QFormLayout(paths_box)
            self.game_edit = QLineEdit(self.cfg.game_exe)
            game_btn = QPushButton("Browse…")
            game_btn.clicked.connect(self._browse_game)
            game_row = QHBoxLayout()
            game_row.addWidget(self.game_edit)
            game_row.addWidget(game_btn)
            paths_form.addRow("Game EXE:", game_row)

            self.home_edit = QLineEdit(self.cfg.larp_home)
            paths_form.addRow("Runtime Home:", self.home_edit)
            self.proton_edit = QLineEdit(self.cfg.proton_path)
            paths_form.addRow("Proton Path:", self.proton_edit)
            layout.addWidget(paths_box)

            gfx_box = QGroupBox("Display, Upscaling & VRAM")
            gfx_form = QFormLayout(gfx_box)
            self.res_cb = QComboBox()
            self.res_cb.setEditable(True)
            self.res_cb.addItems(RESOLUTIONS)
            self.res_cb.setCurrentText(self.cfg.resolution)
            gfx_form.addRow("Resolution:", self.res_cb)

            self.up_cb = QComboBox()
            self.up_cb.addItems(UPSCALERS)
            self.up_cb.setCurrentText(self.cfg.upscaler)
            self.scale_cb = QComboBox()
            self.scale_cb.addItems(SCALES)
            self.scale_cb.setCurrentText(self.cfg.upscaler_scale)
            up_row = QHBoxLayout()
            up_row.addWidget(self.up_cb)
            up_row.addWidget(self.scale_cb)
            gfx_form.addRow("Upscaler / Scale:", up_row)

            self.fg_cb = QComboBox()
            self.fg_cb.addItems(FG_MODES)
            self.fg_cb.setCurrentText(self.cfg.frame_gen)
            gfx_form.addRow("Frame Generation:", self.fg_cb)

            self.cap_cb = QComboBox()
            self.cap_cb.setEditable(True)
            self.cap_cb.addItems(FRAME_CAPS)
            self.cap_cb.setCurrentText(self.cfg.frame_rate)
            gfx_form.addRow("Frame Cap (Flat Pacing):", self.cap_cb)

            self.tex_cb = QComboBox()
            self.tex_cb.addItems(TEX_DETAILS)
            self.tex_cb.setCurrentText(self.cfg.texture_detail)
            gfx_form.addRow("Texture Detail (VRAM):", self.tex_cb)

            self.budget_cb = QComboBox()
            self.budget_cb.setEditable(True)
            self.budget_cb.addItems(STREAM_BUDGETS)
            self.budget_cb.setCurrentText(self.cfg.stream_budget)
            gfx_form.addRow("Stream Budget MB (VRAM):", self.budget_cb)
            layout.addWidget(gfx_box)

            perf_box = QGroupBox("CPU & GPU Performance")
            perf_form = QFormLayout(perf_box)
            self.cores_cb = QComboBox()
            self.cores_cb.addItems(CORE_MODES)
            self.cores_cb.setCurrentText(self.cfg.cores)
            perf_form.addRow("CPU Affinity (LARP_CORES):", self.cores_cb)

            self.async_chk = QCheckBox("Async Compute Queue (LARP_ASYNC_COMPUTE=1)")
            self.async_chk.setChecked(self.cfg.async_compute)
            perf_form.addRow(self.async_chk)

            self.recomp_chk = QCheckBox("Surgical Native Recompilation (LARP_RECOMP=1)")
            self.recomp_chk.setChecked(self.cfg.recomp)
            perf_form.addRow(self.recomp_chk)

            self.xfer_chk = QCheckBox("RADV Transfer Queue (LARP_RADV_TRANSFER_QUEUE=1)")
            self.xfer_chk.setChecked(self.cfg.radv_transfer_queue)
            perf_form.addRow(self.xfer_chk)
            layout.addWidget(perf_box)

            btn_row = QHBoxLayout()
            self.play_btn = QPushButton("Play")
            self.play_btn.clicked.connect(self._launch)
            self.stop_btn = QPushButton("Stop")
            self.stop_btn.setEnabled(False)
            self.stop_btn.clicked.connect(self._stop)
            self.setup_btn = QPushButton("Run Setup")
            self.setup_btn.clicked.connect(self._run_setup)
            self.save_btn = QPushButton("Save Settings")
            self.save_btn.clicked.connect(self._save_only)
            btn_row.addWidget(self.play_btn)
            btn_row.addWidget(self.stop_btn)
            btn_row.addWidget(self.setup_btn)
            btn_row.addWidget(self.save_btn)
            layout.addLayout(btn_row)

            self.log_view = QPlainTextEdit()
            self.log_view.setReadOnly(True)
            self.log_view.setMaximumBlockCount(1000)
            layout.addWidget(self.log_view, 1)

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
                self.log_view.appendPlainText("Sent terminate signal…")

        def _on_output(self) -> None:
            if self.proc:
                data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", errors="replace")
                if data:
                    self.log_view.appendPlainText(data.rstrip())

        def _on_finished(self, code: int) -> None:
            self.log_view.appendPlainText(f"Process exited with code {code}")
            self.play_btn.setEnabled(True)
            self.setup_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    return app.exec()


def main() -> int:
    if "--selftest" in sys.argv:
        return run_selftest()
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
