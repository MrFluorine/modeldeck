"""Real-time system monitor: per-core CPU, memory, swap, GPU, disk, the model server, and the top memory users.

Everything is sampled without admin rights:
  CPU / memory / swap / disk / processes: psutil (all OSes)
  GPU: macOS Apple Silicon via `ioreg` (IOAccelerator PerformanceStatistics); NVIDIA via `nvidia-smi` elsewhere.
"""
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from collections import deque

import psutil
from PySide6.QtCore import QPointF, QProcess, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout,
                               QWidget)

from .panels import run_async

HISTORY = 120


def _core_layout():
    """e.g. '4 performance + 4 efficiency cores' on Apple Silicon; otherwise physical/logical counts."""
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["sysctl", "-n", "hw.perflevel0.logicalcpu", "hw.perflevel1.logicalcpu"],
                                 capture_output=True, text=True, timeout=3).stdout.split()
            if len(out) == 2:
                return f"{out[0]} performance + {out[1]} efficiency cores"
        except (OSError, subprocess.TimeoutExpired):
            pass
    phys, logi = psutil.cpu_count(logical=False), psutil.cpu_count()
    return f"{phys} cores / {logi} threads" if phys and phys != logi else f"{logi} cores"


def _cpu_name():
    if sys.platform == "darwin":
        try:
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                  timeout=3).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return platform.processor() or platform.machine()


class Sparkline(QWidget):
    """A small live chart of the last HISTORY samples (0-100 scale)."""

    def __init__(self):
        super().__init__()
        self.values = deque(maxlen=HISTORY)
        self.color, self.grid = QColor("#39ff14"), QColor("#1d6b2b")
        self.setMinimumHeight(54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def push(self, v):
        self.values.append(max(0.0, min(100.0, float(v))))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pen = QPen(self.grid)
        pen.setStyle(Qt.PenStyle.DotLine)
        p.setPen(pen)
        for frac in (0.25, 0.5, 0.75):
            p.drawLine(0, int(h * frac), w, int(h * frac))
        if len(self.values) < 2:
            return
        step = w / (HISTORY - 1)
        x0 = w - step * (len(self.values) - 1)
        pts = [QPointF(x0 + i * step, h - 1 - v / 100 * (h - 2)) for i, v in enumerate(self.values)]
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        fill = QPainterPath(path)
        fill.lineTo(pts[-1].x(), h)
        fill.lineTo(pts[0].x(), h)
        c = QColor(self.color)
        c.setAlpha(50)
        p.fillPath(fill, c)
        p.setPen(QPen(self.color, 1.6))
        p.drawPath(path)


class CoreBars(QWidget):
    """One vertical bar per logical core, coloured by load."""

    def __init__(self):
        super().__init__()
        self.values = []
        self.fg, self.dim, self.warn, self.hot = QColor("#39ff14"), QColor("#1d6b2b"), QColor("#ffd23f"), QColor("#ff4d4d")
        self.bar = QColor("#39ff14")
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, vals):
        self.values = vals
        self.update()

    def paintEvent(self, _):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n, w, h = len(self.values), self.width(), self.height()
        label_h = 30
        gap = max(4, w // (n * 6))
        bw = (w - gap * (n + 1)) / n
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
        p.setFont(f)
        for i, v in enumerate(self.values):
            x = gap + i * (bw + gap)
            track = QRectF(x, 4, bw, h - label_h - 4)
            p.setPen(QPen(self.dim, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track, 3, 3)
            col = self.bar if v < 60 else self.warn if v < 85 else self.hot
            fill_h = track.height() * v / 100
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x + 1, track.bottom() - fill_h, bw - 2, fill_h), 2, 2)
            p.setPen(self.fg)
            p.drawText(QRectF(x - 6, h - label_h, bw + 12, 14), Qt.AlignmentFlag.AlignCenter, f"{v:.0f}%")
            p.setPen(self.dim)
            p.drawText(QRectF(x - 6, h - 15, bw + 12, 14), Qt.AlignmentFlag.AlignCenter, f"cpu{i}")


class StatCard(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("statCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("dim")
        self.value = QLabel("–")
        self.value.setObjectName("bigValue")
        self.sub = QLabel("")
        self.sub.setObjectName("dim")
        self.chart = Sparkline()
        self.sub.setWordWrap(True)
        self.setMinimumWidth(90)
        for wdg in (self.title, self.value, self.sub):
            lay.addWidget(wdg)
        lay.addWidget(self.chart, 1)


class GPUSampler:
    """Non-blocking GPU readings via a short-lived QProcess per sample."""

    def __init__(self, parent):
        self.parent, self.proc = parent, None
        self.util, self.mem_gb, self.mem_total_gb, self.name = None, None, None, ""
        if sys.platform == "darwin" and platform.machine() == "arm64":
            self.kind, self.name = "apple", "Apple GPU"
        elif shutil.which("nvidia-smi"):
            self.kind, self.name = "nvidia", "NVIDIA GPU"
        else:
            self.kind = None

    def sample(self):
        if not self.kind or (self.proc and self.proc.state() != QProcess.ProcessState.NotRunning):
            return
        self.proc = QProcess(self.parent)
        self.proc.finished.connect(lambda *_, pr=self.proc: self._done(pr))
        if self.kind == "apple":
            self.proc.start("ioreg", ["-r", "-d", "1", "-c", "IOAccelerator"])
        else:
            self.proc.start("nvidia-smi", ["--query-gpu=name,utilization.gpu,memory.used,memory.total",
                                           "--format=csv,noheader,nounits"])

    def stop(self):
        try:
            if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
                self.proc.kill()
                self.proc.waitForFinished(500)
        except RuntimeError:
            pass

    def _done(self, proc):
        try:
            out = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")
        except RuntimeError:          # the window is closing
            return
        if self.kind == "apple":
            m = re.search(r'"Device Utilization %"=(\d+)', out)
            mem = re.search(r'"In use system memory"=(\d+)', out)
            self.util = int(m.group(1)) if m else None
            self.mem_gb = int(mem.group(1)) / (1024 ** 3) if mem else None
        else:
            line = (out.strip().splitlines() or [""])[0]
            parts = [x.strip() for x in line.split(",")]
            if len(parts) >= 4:
                self.name = parts[0]
                try:
                    self.util, self.mem_gb, self.mem_total_gb = float(parts[1]), float(parts[2]) / 1024, float(parts[3]) / 1024
                except ValueError:
                    pass


class SystemPanel(QWidget):
    def __init__(self, server_pid_fn):
        super().__init__()
        self.server_pid_fn = server_pid_fn
        self._srv_proc, self._srv_pid = None, None
        self.gpu = GPUSampler(self)
        psutil.cpu_percent(percpu=True)            # prime the counters
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        head = QHBoxLayout()
        self.cpu_name = QLabel(f"{_cpu_name()} · {_core_layout()} · "
                               f"{psutil.virtual_memory().total / (1024 ** 3):.0f} GB RAM · {platform.system()} {platform.release()}")
        self.cpu_name.setObjectName("dim")
        self.cpu_name.setWordWrap(True)
        head.addWidget(self.cpu_name, 1)
        head.addWidget(QLabel("Refresh"))
        self.rate = QComboBox()
        for label, ms in (("0.5 s", 500), ("1 s", 1000), ("2 s", 2000)):
            self.rate.addItem(label, ms)
        self.rate.setCurrentIndex(1)
        self.rate.currentIndexChanged.connect(lambda: self.timer.setInterval(self.rate.currentData()))
        head.addWidget(self.rate)
        lay.addLayout(head)

        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        self.c_cpu, self.c_ram, self.c_swap, self.c_gpu = (StatCard("CPU (all cores)"), StatCard("Memory"),
                                                           StatCard("Swap"), StatCard(self.gpu.name or "GPU"))
        self.cards = (self.c_cpu, self.c_ram, self.c_swap, self.c_gpu)
        lay.addLayout(self.grid, 2)

        lbl = QLabel("Per-core usage")
        lbl.setObjectName("dim")
        lay.addWidget(lbl)
        self.cores = CoreBars()
        lay.addWidget(self.cores, 2)

        self.bottom = bottom = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.server_box = QLabel("Model server: not running")
        self.server_box.setObjectName("console")
        self.server_box.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.server_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.server_box.setMinimumWidth(10)
        self.server_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.top_box = QLabel("")
        self.top_box.setMinimumWidth(10)
        self.top_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.top_box.setObjectName("console")
        self.top_box.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.top_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bottom.addWidget(self.server_box, 1)
        bottom.addWidget(self.top_box, 1)
        lay.addLayout(bottom, 1)

        self._layout_mode = None
        self._relayout(wide=True)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._n = 0
        self._top_busy = False

    def _relayout(self, wide: bool):
        """Wide: 4 cards in a row, boxes side by side. Narrow (e.g. docked beside the chat): 2x2, boxes stacked."""
        if self._layout_mode == wide:
            return
        self._layout_mode = wide
        for c in self.cards:
            self.grid.removeWidget(c)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, 0 if wide else i // 2, i if wide else i % 2)
        self.bottom.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self.cpu_name.setVisible(True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout(e.size().width() >= 640)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._top_busy:                     # fill "top memory users" right away
            self._top_busy = True
            run_async(self, self._top_processes, self._show_top)

    def shutdown(self):
        self.timer.stop()
        self.gpu.stop()

    # ---- theme ----
    def set_theme(self, t):
        fg, dim = QColor(t["accent"]), QColor(t["border"])
        for c in (self.c_cpu, self.c_ram, self.c_swap, self.c_gpu):
            c.chart.color, c.chart.grid = fg, dim
            c.chart.update()
        self.cores.fg, self.cores.dim, self.cores.bar = QColor(t["fg"]), dim, fg
        self.cores.update()

    # ---- sampling ----
    def _tick(self):
        self._n += 1
        per = psutil.cpu_percent(percpu=True)
        total = sum(per) / len(per) if per else 0
        freq = psutil.cpu_freq()
        self.cores.set_values(per)
        self.c_cpu.value.setText(f"{total:.0f}%")
        load = os.getloadavg() if hasattr(os, "getloadavg") else None
        self.c_cpu.sub.setText((f"{freq.current / 1000:.2f} GHz · " if freq and freq.current else "") +
                               (f"load {load[0]:.1f} {load[1]:.1f} {load[2]:.1f}" if load else ""))
        self.c_cpu.chart.push(total)

        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        used = vm.total - vm.available
        self.c_ram.value.setText(f"{used / (1024 ** 3):.1f} / {vm.total / (1024 ** 3):.0f} GB")
        self.c_ram.sub.setText(f"{used / vm.total * 100:.0f}% used · {vm.available / (1024 ** 3):.1f} GB available")
        self.c_ram.chart.push(used / vm.total * 100)
        self.c_swap.value.setText(f"{sw.used / (1024 ** 3):.2f} GB")
        disk = shutil.disk_usage(os.path.expanduser("~"))
        self.c_swap.sub.setText(f"of {sw.total / (1024 ** 3):.1f} GB · disk free {disk.free / (1024 ** 3):.1f} GB")
        self.c_swap.chart.push(sw.used / sw.total * 100 if sw.total else 0)

        self.gpu.sample()
        if self.gpu.kind is None:
            self.c_gpu.value.setText("n/a")
            self.c_gpu.sub.setText("no supported GPU reader")
        elif self.gpu.util is not None:
            self.c_gpu.value.setText(f"{self.gpu.util:.0f}%")
            mem = f"{self.gpu.mem_gb:.2f} GB in use" if self.gpu.mem_gb is not None else ""
            if self.gpu.mem_total_gb:
                mem += f" of {self.gpu.mem_total_gb:.0f} GB"
            self.c_gpu.sub.setText(mem + (" (shared with RAM)" if self.gpu.kind == "apple" else ""))
            self.c_gpu.chart.push(self.gpu.util)

        self._server_stats()
        if self._n % 3 == 1 and self.isVisible() and not self._top_busy:
            self._top_busy = True
            run_async(self, self._top_processes, self._show_top)

    def _server_stats(self):
        pid = self.server_pid_fn()
        if not pid:
            self._srv_proc, self._srv_pid = None, None
            self.server_box.setText("MODEL SERVER\n  not running")
            return
        try:
            if pid != self._srv_pid:
                self._srv_proc, self._srv_pid = psutil.Process(pid), pid
                self._srv_proc.cpu_percent(None)
            p = self._srv_proc
            with p.oneshot():
                cpu = p.cpu_percent(None)
                rss = p.memory_info().rss / (1024 ** 3)
                threads = p.num_threads()
                up = time.time() - p.create_time()
            self.server_box.setText(
                "MODEL SERVER\n"
                f"  pid      {pid}\n"
                f"  cpu      {cpu:.0f}%  (100% = one full core)\n"
                f"  memory   {rss:.2f} GB resident\n"
                + (f"  gpu mem  {self.gpu.mem_gb:.2f} GB (all apps)\n" if self.gpu.mem_gb is not None else "")
                + f"  threads  {threads}\n"
                f"  uptime   {int(up // 60)}m {int(up % 60)}s")
        except psutil.Error:
            self.server_box.setText("MODEL SERVER\n  not running")

    @staticmethod
    def _top_processes():
        procs = []
        for p in psutil.process_iter(["name", "memory_info"]):
            mi = p.info.get("memory_info")
            if mi:
                procs.append((mi.rss, p.info.get("name") or "?", p.pid))
        procs.sort(reverse=True)
        return procs[:7]

    def _show_top(self, procs):
        self._top_busy = False
        if isinstance(procs, Exception):
            return
        lines = ["TOP MEMORY USERS"] + [f"  {rss / (1024 ** 3):5.2f} GB  {name[:28]:<28} {pid}" for rss, name, pid in procs]
        self.top_box.setText("\n".join(lines))
