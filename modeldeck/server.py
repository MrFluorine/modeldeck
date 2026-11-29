"""Starts, watches and stops the model server for the selected backend.

States: idle -> starting -> ready -> (stopping -> idle) or crashed.
A crash (e.g. out of memory) only ends the server process; the app keeps running and shows why.
"""
import json
import os
import time

import psutil

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .backends.base import free_port

START_TIMEOUT_S = 15 * 60          # first load may download the model
OOM_HINTS = ("out of memory", "memory", "killed", "insufficient", "metal", "allocate")


class ServerManager(QObject):
    stateChanged = Signal(str, str)     # state, message
    logLine = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state, self.backend, self.model, self.base_url, self.api_model = "idle", None, None, None, None
        self.proc = None
        self.tail = []
        self.net = QNetworkAccessManager(self)
        self.poll = QTimer(self, interval=1000)
        self.poll.timeout.connect(self._check_health)
        self.elapsed = 0
        self._health_inflight = False

    # ---------------- public ----------------
    def start(self, backend, model: str):
        if self.state in ("starting", "ready"):
            self.stop(silent=True)
        self.backend, self.model, self.api_model = backend, model, backend.api_model_name(model)
        self.tail, self.elapsed = [], 0
        if backend.manages_process:
            port = free_port()
            program, args, extra_env = backend.command(model, port)
            self.base_url = backend.base_url(port)
            env = QProcessEnvironment.systemEnvironment()
            env.insert("PYTHONUNBUFFERED", "1")
            for k, v in extra_env.items():
                env.insert(k, v)
            self.proc = QProcess(self)
            self.proc.setProcessEnvironment(env)
            self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.proc.readyReadStandardOutput.connect(self._read_output)
            self.proc.finished.connect(self._on_finished)
            self.proc.errorOccurred.connect(self._on_error)
            self._log(f"$ {program} {' '.join(args)}")
            if extra_env:
                self._log("  env: " + " ".join(f"{k}={v}" for k, v in extra_env.items()))
            self._set("starting", f"Starting {backend.label}: {model}")
            self.proc.start(program, args)
        else:
            self.base_url = backend.base_url(None)
            self._set("starting", f"Loading {model} in {backend.label}")
            warm = backend.warmup(self.base_url, model)
            if warm:
                url, body = warm
                req = QNetworkRequest(QUrl(url))
                req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
                req.setTransferTimeout(START_TIMEOUT_S * 1000)
                reply = self.net.post(req, json.dumps(body).encode())
                reply.finished.connect(lambda r=reply: self._on_warmup(r))
                return
        self.poll.start()

    def stop(self, silent=False):
        self.poll.stop()
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            self._set("stopping", "Stopping server…")
            if silent:
                self._terminate_blocking()
                return
            self.proc.terminate()
            proc = self.proc
            QTimer.singleShot(5000, lambda: proc.state() != QProcess.ProcessState.NotRunning and proc.kill())
        else:
            if self.backend is not None and not self.backend.manages_process and self.model:
                self.backend.unload(self.base_url, self.model)
            self._set("idle", "Unloaded" if self.model else "")

    def pid(self):
        if self.proc and self.proc.state() == QProcess.ProcessState.Running:
            return int(self.proc.processId())
        return None

    def shutdown(self):
        """Called when the app closes: make sure no server is left running."""
        self.poll.stop()
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            self._terminate_blocking()

    def _terminate_blocking(self, timeout=5.0):
        """Stop the server process and its children without running a nested Qt event loop
        (QProcess.waitForFinished can hang while other timers keep firing)."""
        pid = self.pid()
        try:
            procs = [psutil.Process(pid)] + psutil.Process(pid).children(recursive=True) if pid else []
        except psutil.Error:
            procs = []
        for p in procs:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(procs, timeout=timeout)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(alive, timeout=2)
        if self.proc is not None:
            proc, self.proc = self.proc, None
            proc.blockSignals(True)               # we already know it ended: no crash report, no late log reads
            for _ in range(40):                   # let Qt notice the exit (the OS process is already gone)
                if proc.state() == QProcess.ProcessState.NotRunning:
                    break
                QCoreApplication.processEvents()
                time.sleep(0.025)
            self._graveyard = getattr(self, "_graveyard", []) + [proc]
        self._set("idle", "Server stopped")

    # ---------------- internals ----------------
    def _set(self, state, msg):
        self.state = state
        self.stateChanged.emit(state, msg)

    def _log(self, line):
        self.tail = (self.tail + [line])[-200:]
        self.logLine.emit(line)

    def _read_output(self):
        if self.proc is None:
            return
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in data.replace("\r", "\n").splitlines():
            if line.strip():
                self._log(line)

    def _check_health(self):
        self.elapsed += 1
        if self.elapsed > START_TIMEOUT_S:
            self.poll.stop()
            self._set("crashed", f"Server did not become ready within {START_TIMEOUT_S // 60} minutes.")
            self.stop()
            return
        if self._health_inflight or not self.base_url:
            return
        self._health_inflight = True
        req = QNetworkRequest(QUrl(self.base_url + self.backend.health_path))
        req.setTransferTimeout(3000)
        reply = self.net.get(req)
        reply.finished.connect(lambda r=reply: self._on_health(r))

    def _on_health(self, reply):
        self._health_inflight = False
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        body = bytes(reply.readAll())
        reply.deleteLater()
        if self.state != "starting":
            return
        failure = self.backend.health_failure(int(status), body)
        if failure:
            self.poll.stop()
            self._set("crashed", failure)
            if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
                self.proc.kill()
            return
        if self.backend.is_ready(int(status), body):
            self.poll.stop()
            self._set("ready", f"Ready: {self.model}")
        else:
            prog = self.backend.health_progress(int(status), body)
            self.stateChanged.emit("starting", f"Loading {self.model}… {prog + ' · ' if prog else ''}{self.elapsed}s")

    def _on_warmup(self, reply):
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        body = bytes(reply.readAll()).decode("utf-8", "replace")
        err = reply.error()
        reply.deleteLater()
        if err == QNetworkReply.NetworkError.NoError and int(status) == 200:
            self._set("ready", f"Ready: {self.model}")
        else:
            self._log(f"warm-up failed: HTTP {status} {reply.errorString()} {body[:300]}")
            self._set("crashed", f"Could not load {self.model}: {body[:200] or reply.errorString()}")

    def _on_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.poll.stop()
            self._set("crashed", f"Could not start the server program ({self.proc.program()}). Check the path in Model settings.")

    def _on_finished(self, code, status):
        self.poll.stop()
        if self.state == "stopping":
            self._set("idle", "Server stopped")
            return
        if self.state == "crashed":
            return
        tail = "\n".join(self.tail[-12:])
        oom = status == QProcess.ExitStatus.CrashExit or code in (-9, 9, 137) or \
            any(h in tail.lower() for h in OOM_HINTS)
        hint = " It may have run out of memory: try a smaller model, a shorter context, or close other apps." if oom else ""
        self._set("crashed", f"Server exited (code {code}).{hint}\n\nLast output:\n{tail}")
