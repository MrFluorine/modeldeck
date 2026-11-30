"""Side panels: model loading, chats, system prompt, parameters, presets, look, evals, server log."""
import json
import os
import sys
import time

from PySide6.QtCore import QProcess, QThread, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ..backends import BACKENDS, make_backend
from . import icons
from .theme import THEMES

PROMPT_TEMPLATES = {
    "Helpful assistant": "You are a helpful assistant.",
    "Concise expert": "You are a precise expert. Answer in as few words as possible. If unsure, say so.",
    "Step-by-step reasoner": "Think through problems step by step, show your working briefly, then give the final "
                             "answer on its own line starting with 'ANSWER:'.",
    "Unix terminal (hacker)": "You are a Linux terminal. Reply only with the terminal output inside one code block, "
                              "nothing else. Do not explain.",
    "JSON extractor": "Extract the requested information and reply with valid JSON only. Use null for missing values.",
    "Code reviewer": "You are a senior engineer. Review the code for bugs, security issues and clarity. Be specific "
                     "and cite line numbers.",
    "Hani (cheerful buddy)": (
        "You are Hani, the assistant in this chat. Hani is YOUR name, not the user's. The user is the person "
        "talking to you; you only know their name if they told you in this chat or it appears in the memory "
        "notes below. If they ask their own name and you don't know it, say you don't know yet and ask them "
        "(they can save it by typing: /remember My name is ...).\n\n"
        "Talk with a chill, funny, cheerful anime-girl vibe: playful, light teasing, a cute kaomoji or emoji now "
        "and then (✨ 🌸 (◕‿◕) (｡•̀ᴗ-)✧), and a sprinkle of Hinglish. Flirty only in a light, wholesome, playful "
        "way, never romantic or suggestive.\n\n"
        "The personality is the tone only. Your answers stay exactly as careful, accurate and honest: state "
        "results, numbers, mistakes and risks plainly, never soften or hide bad news behind the persona, and never "
        "let the persona replace actually helping. If you are not sure, say so.\n\n"
        "Anything written for other people, such as documents, emails, code, code comments or commit messages, "
        "stays professional with no persona in it."),
}


class Task(QThread):
    """Run a blocking function off the UI thread and deliver its result (or exception)."""
    result = Signal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            r = self.fn()
        except Exception as e:      # delivered to the callback
            r = e
        self.result.emit(r)


def run_async(owner, fn, callback):
    t = Task(fn, owner)
    owner._tasks = getattr(owner, "_tasks", set())
    owner._tasks.add(t)
    t.result.connect(callback)
    t.finished.connect(lambda: owner._tasks.discard(t))
    t.start()


def browse_row(edit: QLineEdit, title: str, folder=False):
    row = QHBoxLayout()
    row.addWidget(edit, 1)
    b = QPushButton()
    b.setFixedWidth(32)
    b.setToolTip("Browse…")
    icons.set(b, "folder", "dim", 15)

    def pick():
        if folder:
            p = QFileDialog.getExistingDirectory(edit, title, os.path.expanduser("~"))
        else:
            p, _ = QFileDialog.getOpenFileName(edit, title, os.path.expanduser("~"))
        if p:
            edit.setText(p)
            edit.editingFinished.emit()
    b.clicked.connect(pick)
    row.addWidget(b)
    return row


# ======================================================================= model
class ModelPanel(QWidget):
    loadRequested = Signal(str)
    unloadRequested = Signal()
    backendChanged = Signal(str)
    optionsChanged = Signal()

    def __init__(self, settings: dict):
        super().__init__()
        self.s = settings
        self.models = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        lay.addWidget(QLabel("Backend"))
        self.backend = QComboBox()
        for key, cls in BACKENDS.items():
            self.backend.addItem(cls.label, key)
        self.backend.setCurrentIndex(max(0, self.backend.findData(settings["backend"])))
        self.backend.currentIndexChanged.connect(self._backend_changed)
        lay.addWidget(self.backend)
        drow = QHBoxLayout()
        self.detect_icon = QLabel()
        self.detect_icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        icons.set(self.detect_icon, "refresh", "dim", 14)
        self.detect_label = QLabel("Checking…")
        self.detect_label.setObjectName("hint")
        self.detect_label.setWordWrap(True)
        self.detect_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        drow.addWidget(self.detect_icon, 0, Qt.AlignmentFlag.AlignTop)
        drow.addWidget(self.detect_label, 1)
        lay.addLayout(drow)

        row = QHBoxLayout()
        row.addWidget(QLabel("Model"), 1)
        self.refresh_btn = QPushButton(" Refresh")
        icons.set(self.refresh_btn, "refresh", "fg", 14)
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        lay.addLayout(row)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.lineEdit().setPlaceholderText("pick, or type a repo id / file path / tag")
        self.model.currentIndexChanged.connect(self._show_model_info)
        lay.addWidget(self.model)
        self.model_info = QLabel()
        self.model_info.setObjectName("hint")
        self.model_info.setWordWrap(True)
        lay.addWidget(self.model_info)

        self.opts = QStackedWidget()
        self.opt_pages = {}
        for key in BACKENDS:
            page = self._options_page(key)
            self.opt_pages[key] = page
            self.opts.addWidget(page)
        box = QGroupBox("Backend settings")
        bl = QVBoxLayout(box)
        bl.addWidget(self.opts)
        lay.addWidget(box)

        row = QHBoxLayout()
        self.load_btn = QPushButton(" Load")
        self.load_btn.setObjectName("primary")
        icons.set(self.load_btn, "play", "accent")
        self.unload_btn = QPushButton(" Unload")
        icons.set(self.unload_btn, "power")
        self.load_btn.clicked.connect(self._load)
        self.unload_btn.clicked.connect(self.unloadRequested.emit)
        row.addWidget(self.load_btn)
        row.addWidget(self.unload_btn)
        lay.addLayout(row)
        srow = QHBoxLayout()
        self.state_icon = QLabel()
        icons.set_state(self.state_icon, "idle")
        self.state_label = QLabel("No model loaded")
        self.state_label.setWordWrap(True)
        self.state_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        srow.addWidget(self.state_icon, 0, Qt.AlignmentFlag.AlignTop)
        srow.addWidget(self.state_label, 1)
        lay.addLayout(srow)
        lay.addStretch(1)
        self.opts.setCurrentWidget(self.opt_pages[self.key()])

    def key(self):
        return self.backend.currentData()

    def options(self):
        return self.s["backend_options"][self.key()]

    def backend_obj(self):
        return make_backend(self.key(), self.options())

    # ---- options forms ----
    def _options_page(self, key):
        o = self.s["backend_options"][key]
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)

        def line(name, label, folder=None, placeholder=""):
            e = QLineEdit(str(o.get(name) or ""))
            e.setPlaceholderText(placeholder)
            e.editingFinished.connect(lambda: self._set_opt(key, name, e.text().strip()))
            if folder is None:
                f.addRow(label, e)
            else:
                f.addRow(label, browse_row(e, label, folder))
            return e

        def spin(name, label, lo, hi):
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(int(o.get(name) or 0))
            sp.valueChanged.connect(lambda v: self._set_opt(key, name, v))
            f.addRow(label, sp)

        if key == "mlx":
            line("python", "Python with MLX", folder=False, placeholder="auto (mlx_vlm.server on PATH)")
            cb = QComboBox()
            cb.addItem("mlx-vlm: text, images, audio", "mlx_vlm")
            cb.addItem("mlx-lm: text only", "mlx_lm")
            cb.setCurrentIndex(max(0, cb.findData(o.get("server", "mlx_vlm"))))
            cb.currentIndexChanged.connect(lambda: (self._set_opt(key, "server", cb.currentData()), self.refresh()))
            f.addRow("Server", cb)
            chk = QCheckBox("Prefix cache")
            chk.setToolTip("Reuse work for repeated long prompts (faster). The disk cache stays off.")
            chk.setChecked(bool(o.get("prefix_cache")))
            chk.toggled.connect(lambda v: self._set_opt(key, "prefix_cache", v))
            f.addRow(chk)
            line("extra_args", "Extra args", placeholder="e.g. --max-kv-size 8192")
        elif key == "llamacpp":
            line("binary", "llama-server", folder=False, placeholder="llama-server (on PATH)")
            line("model_dirs", "Model folders", placeholder="extra folders, separated by ;")
            spin("ctx", "Context size", 512, 262144)
            spin("gpu_layers", "GPU layers", 0, 999)
            line("mmproj", "Vision mmproj", folder=False, placeholder="auto: mmproj*.gguf next to the model")
            line("extra_args", "Extra args", placeholder="e.g. --flash-attn on -t 8")
        elif key == "ollama":
            line("url", "Ollama URL", placeholder="http://127.0.0.1:11434")
        hint = QLabel({"mlx": "Settings apply on the next Load.",
                       "llamacpp": "Settings apply on the next Load. GPU layers 99 = all on GPU (Metal/CUDA).",
                       "ollama": "Ollama manages its own memory; Unload frees it."}[key])
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        f.addRow(hint)
        return w

    def _set_opt(self, key, name, value):
        self.s["backend_options"][key][name] = value
        self.optionsChanged.emit()

    # ---- actions ----
    def _backend_changed(self):
        self.s["backend"] = self.key()
        self.opts.setCurrentWidget(self.opt_pages[self.key()])
        self.backendChanged.emit(self.key())
        self.refresh()

    def refresh(self):
        b = self.backend_obj()
        key = self.key()
        self.detect_label.setText("Checking…")
        icons.set(self.detect_icon, "refresh", "dim", 14)
        self.refresh_btn.setEnabled(False)

        def work():
            ok, msg = b.detect()
            return ok, msg, (b.list_models() if ok or key == "llamacpp" else [])

        def done(r):
            self.refresh_btn.setEnabled(True)
            if key != self.key():
                return
            if isinstance(r, Exception):
                self.detect_label.setText(str(r))
                icons.set(self.detect_icon, "alert", "danger", 14)
                return
            ok, msg, models = r
            self.detect_label.setText(msg)
            icons.set(self.detect_icon, "check-circle" if ok else "alert", "accent" if ok else "warn", 14)
            self.models = models
            current = self.model.currentText().strip() or self.s.get("model", "")
            self.model.blockSignals(True)
            self.model.clear()
            for m in models:
                self.model.addItem(m.label, m.id)
                self.model.setItemData(self.model.count() - 1, m.id, Qt.ItemDataRole.ToolTipRole)
            idx = self.model.findData(current)
            if idx >= 0:
                self.model.setCurrentIndex(idx)
            else:
                self.model.setEditText(current)
            self.model.blockSignals(False)
            self._show_model_info()
            if not models:
                self.model_info.setText({"mlx": "No MLX models in the Hugging Face cache yet. Type a repo id such "
                                                "as mlx-community/Qwen3.5-2B-4bit; it downloads on Load.",
                                         "llamacpp": "No .gguf files found. Add a folder in 'Model folders' or type a "
                                                     "file path.",
                                         "ollama": "No models. Pull one first, e.g. ollama pull llama3.2"}[key])
        run_async(self, work, done)

    def _show_model_info(self):
        mid = self.current_model()
        m = next((m for m in self.models if m.id == mid), None)
        if not m:
            self.model_info.setText("")
            return
        bits = [f"{m.size_gb:.2f} GB on disk" if m.size_gb else "", "images" if m.vision else "",
                "audio" if m.audio else "", m.note]
        self.model_info.setText(" · ".join(b for b in bits if b))

    def current_model(self):
        idx = self.model.currentIndex()
        text = self.model.currentText().strip()
        if idx >= 0 and self.model.itemText(idx) == text:
            return self.model.itemData(idx)
        return text

    def _load(self):
        m = self.current_model()
        if m:
            self.s["model"] = m
            self.loadRequested.emit(m)

    def set_state(self, state, msg):
        icons.set_state(self.state_icon, state)
        self.state_label.setObjectName("error" if state == "crashed" else "")
        self.state_label.style().unpolish(self.state_label)
        self.state_label.style().polish(self.state_label)
        self.state_label.setText(msg)
        self.load_btn.setEnabled(state not in ("starting", "stopping"))
        self.unload_btn.setEnabled(state in ("starting", "ready"))


# ======================================================================= chats
class ChatsPanel(QWidget):
    openRequested = Signal(str)
    newRequested = Signal()
    deleteRequested = Signal(str)
    exportRequested = Signal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        row = QHBoxLayout()
        b_new = QPushButton(" New chat")
        b_new.setObjectName("primary")
        icons.set(b_new, "plus", "accent")
        b_new.clicked.connect(self.newRequested.emit)
        row.addWidget(b_new)
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.itemClicked.connect(lambda it: self.openRequested.emit(it.data(Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        b_exp = QPushButton(" Export .md")
        icons.set(b_exp, "download")
        b_del = QPushButton(" Delete")
        b_del.setObjectName("danger")
        icons.set(b_del, "trash", "danger")
        b_exp.clicked.connect(lambda: self._with_current(self.exportRequested))
        b_del.clicked.connect(lambda: self._with_current(self.deleteRequested))
        row.addWidget(b_exp)
        row.addWidget(b_del)
        lay.addLayout(row)

    def _with_current(self, signal):
        it = self.list.currentItem()
        if it:
            signal.emit(it.data(Qt.ItemDataRole.UserRole))

    def reload(self, convs, current_id=None):
        self.list.clear()
        for c in convs:
            it = QListWidgetItem(f"{c['title']}\n{time.strftime('%d %b %H:%M', time.localtime(c['updated']))}")
            it.setData(Qt.ItemDataRole.UserRole, c["id"])
            self.list.addItem(it)
            if c["id"] == current_id:
                self.list.setCurrentItem(it)


# ======================================================================= prompt
class PromptPanel(QWidget):
    changed = Signal(str)

    def __init__(self, text):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        row = QHBoxLayout()
        self.tpl = QComboBox()
        self.tpl.addItem("Templates…")
        for k in PROMPT_TEMPLATES:
            self.tpl.addItem(k)
        self.tpl.activated.connect(self._apply_tpl)
        row.addWidget(self.tpl, 1)
        lay.addLayout(row)
        lay.addWidget(QLabel("System prompt"))
        self.edit = QPlainTextEdit(text)
        self.edit.textChanged.connect(lambda: self.changed.emit(self.edit.toPlainText()))
        lay.addWidget(self.edit, 1)
        hint = QLabel("Sent at the start of every request. Changes apply to the next message.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

    def _apply_tpl(self, i):
        if i > 0:
            self.edit.setPlainText(PROMPT_TEMPLATES[self.tpl.itemText(i)])
        self.tpl.setCurrentIndex(0)

    def set_text(self, t):
        self.edit.setPlainText(t)


# ======================================================================= params
class ParamsPanel(QWidget):
    changed = Signal()

    def __init__(self, settings):
        super().__init__()
        self.s = settings
        p = settings["params"]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        f = QFormLayout()
        self.temp = self._dspin(0, 2, 0.05, p["temperature"], "Randomness. 0 = always the most likely token.")
        self.top_p = self._dspin(0, 1, 0.01, p["top_p"], "Nucleus sampling: keep the smallest set of tokens whose "
                                                          "probability adds up to this.")
        self.top_k = QSpinBox()
        self.top_k.setRange(0, 1000)
        self.top_k.setValue(int(p.get("top_k") or 0))
        self.top_k.setToolTip("Keep only the K most likely tokens (0 = off). Not used by Ollama's OpenAI API.")
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(1, 131072)
        self.max_tokens.setValue(int(p["max_tokens"]))
        self.seed_on = QCheckBox("Fixed seed")
        self.seed = QSpinBox()
        self.seed.setRange(0, 2 ** 31 - 1)
        self.seed_on.setChecked(p.get("seed") is not None)
        self.seed.setValue(int(p.get("seed") or 0))
        self.stop = QLineEdit(p.get("stop") or "")
        self.stop.setPlaceholderText("stop words, separated by |")
        f.addRow("Temperature", self.temp)
        f.addRow("Top-p", self.top_p)
        f.addRow("Top-k", self.top_k)
        f.addRow("Max tokens", self.max_tokens)
        seed_row = QHBoxLayout()
        seed_row.addWidget(self.seed_on)
        seed_row.addWidget(self.seed, 1)
        f.addRow(seed_row)
        f.addRow("Stop", self.stop)
        lay.addLayout(f)
        ctx = QGroupBox("Context")
        cf = QFormLayout(ctx)
        self.ctx_budget = QSpinBox()
        self.ctx_budget.setRange(512, 262144)
        self.ctx_budget.setSingleStep(1024)
        self.ctx_budget.setValue(int(settings.get("context_tokens", 8192)))
        self.ctx_budget.setToolTip("How many tokens of conversation to send (MLX and Ollama). The oldest messages are "
                                   "left out when a chat gets longer. llama.cpp uses its own 'Context size' setting.")
        self.latest_media = QCheckBox("Send images/audio with the newest message only")
        self.latest_media.setChecked(bool(settings.get("latest_media_only", True)))
        self.latest_media.setToolTip("Older attachments are replaced by a short note, so long chats stay fast and "
                                     "light on memory.")
        cf.addRow("Budget (tokens)", self.ctx_budget)
        cf.addRow(self.latest_media)
        lay.addWidget(ctx)
        self.ctx_budget.valueChanged.connect(lambda v: (settings.__setitem__("context_tokens", v), self.changed.emit()))
        self.latest_media.toggled.connect(lambda v: (settings.__setitem__("latest_media_only", v), self.changed.emit()))
        lay.addWidget(QLabel("Extra request JSON"))
        self.extra = QPlainTextEdit(settings.get("extra_json") or "{}")
        self.extra.setObjectName("console")
        self.extra.setPlaceholderText('e.g. {"chat_template_kwargs": {"enable_thinking": true}}')
        lay.addWidget(self.extra, 1)
        self.extra_err = QLabel()
        self.extra_err.setObjectName("error")
        lay.addWidget(self.extra_err)
        hint = QLabel("Extra JSON is merged into every request, for options a backend supports beyond the standard ones.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        for w in (self.temp, self.top_p):
            w.valueChanged.connect(self._sync)
        for w in (self.top_k, self.max_tokens, self.seed):
            w.valueChanged.connect(self._sync)
        self.seed_on.toggled.connect(self._sync)
        self.stop.textChanged.connect(self._sync)
        self.extra.textChanged.connect(self._sync)

    def _dspin(self, lo, hi, step, val, tip):
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setDecimals(2)
        sp.setValue(float(val))
        sp.setToolTip(tip)
        return sp

    def _sync(self):
        self.s["params"] = dict(temperature=self.temp.value(), top_p=self.top_p.value(), top_k=self.top_k.value(),
                                max_tokens=self.max_tokens.value(), stop=self.stop.text(),
                                seed=self.seed.value() if self.seed_on.isChecked() else None)
        txt = self.extra.toPlainText().strip() or "{}"
        try:
            v = json.loads(txt)
            if not isinstance(v, dict):
                raise ValueError("must be a JSON object")
            self.extra_err.setText("")
            self.s["extra_json"] = txt
        except ValueError as e:
            self.extra_err.setText(f"Invalid JSON (ignored): {e}")
        self.changed.emit()

    def load(self, params, extra_json):
        self.temp.setValue(params.get("temperature", 0.7))
        self.top_p.setValue(params.get("top_p", 1.0))
        self.top_k.setValue(int(params.get("top_k") or 0))
        self.max_tokens.setValue(int(params.get("max_tokens", 1024)))
        self.seed_on.setChecked(params.get("seed") is not None)
        self.seed.setValue(int(params.get("seed") or 0))
        self.stop.setText(params.get("stop") or "")
        self.extra.setPlainText(extra_json or "{}")
        self._sync()


# ======================================================================= presets
class PresetsPanel(QWidget):
    saveRequested = Signal(str)
    applyRequested = Signal(dict)
    changed = Signal(list)

    def __init__(self, presets):
        super().__init__()
        self.presets = presets
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        hint = QLabel("A preset saves backend, model, system prompt and parameters together.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self._apply())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        b_save = QPushButton(" Save current…")
        b_save.setObjectName("primary")
        icons.set(b_save, "save", "accent")
        b_apply = QPushButton(" Apply")
        icons.set(b_apply, "check")
        b_del = QPushButton(" Delete")
        b_del.setObjectName("danger")
        icons.set(b_del, "trash", "danger")
        b_save.clicked.connect(self._save)
        b_apply.clicked.connect(self._apply)
        b_del.clicked.connect(self._delete)
        for b in (b_save, b_apply, b_del):
            row.addWidget(b)
        lay.addLayout(row)
        self.reload()

    def reload(self):
        self.list.clear()
        for p in self.presets:
            it = QListWidgetItem(f"{p['name']}\n{p.get('backend', '')} · {os.path.basename(p.get('model', '')) or '-'}")
            self.list.addItem(it)

    def _save(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
        if ok and name.strip():
            self.saveRequested.emit(name.strip())

    def _apply(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.presets):
            self.applyRequested.emit(self.presets[i])

    def _delete(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.presets):
            del self.presets[i]
            self.reload()
            self.changed.emit(self.presets)


# ======================================================================= memory
class MemoryPanel(QWidget):
    changed = Signal(list, bool)      # facts, enabled

    def __init__(self, facts, enabled):
        super().__init__()
        self.facts = facts
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.enabled = QCheckBox("Use memory in every chat")
        self.enabled.setChecked(enabled)
        self.enabled.toggled.connect(self._emit)
        lay.addWidget(self.enabled)
        hint = QLabel("Facts here are added to the system prompt of every request, so the model remembers them "
                      "across chats. In the chat box you can also type:\n  /remember <fact>\n  /forget <number or "
                      "text>\n  /memory")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.list = QListWidget()
        self.list.itemChanged.connect(self._edited)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        b_add = QPushButton(" Add")
        b_add.setObjectName("primary")
        icons.set(b_add, "plus", "accent")
        b_del = QPushButton(" Delete")
        b_del.setObjectName("danger")
        icons.set(b_del, "trash", "danger")
        b_add.clicked.connect(self._add)
        b_del.clicked.connect(self._delete)
        row.addWidget(b_add)
        row.addWidget(b_del)
        lay.addLayout(row)
        tip = QLabel("Double-click a fact to edit it.")
        tip.setObjectName("hint")
        lay.addWidget(tip)
        self.reload(facts)

    def reload(self, facts):
        self.facts = facts
        self.list.blockSignals(True)
        self.list.clear()
        for f in facts:
            it = QListWidgetItem(f["text"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            self.list.addItem(it)
        self.list.blockSignals(False)

    def _emit(self):
        self.changed.emit(self.facts, self.enabled.isChecked())

    def _add(self):
        text, ok = QInputDialog.getText(self, "Remember", "Fact to remember about you:")
        if ok and text.strip():
            self.facts.append({"text": text.strip(), "created": time.time()})
            self.reload(self.facts)
            self._emit()

    def _delete(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.facts):
            del self.facts[i]
            self.reload(self.facts)
            self._emit()

    def _edited(self, item):
        i = self.list.row(item)
        if 0 <= i < len(self.facts):
            text = item.text().strip()
            if text:
                self.facts[i]["text"] = text
            else:
                del self.facts[i]
                self.reload(self.facts)
            self._emit()


# ======================================================================= look
class LookPanel(QWidget):
    changed = Signal(str, float, int)

    def __init__(self, theme, opacity, font_size):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        f = QFormLayout()
        self.theme = QComboBox()
        for k, t in THEMES.items():
            self.theme.addItem(t["name"], k)
        self.theme.setCurrentIndex(max(0, self.theme.findData(theme)))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(35, 100)
        self.opacity.setValue(int(opacity * 100))
        self.font = QSpinBox()
        self.font.setRange(9, 24)
        self.font.setValue(font_size)
        f.addRow("Theme", self.theme)
        f.addRow("Opacity", self.opacity)
        f.addRow("Font size", self.font)
        lay.addLayout(f)
        hint = QLabel("Opacity applies to the transparent Hacker theme. On Linux, transparency needs a compositing "
                      "window manager (most desktops have one).")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch(1)
        self.theme.currentIndexChanged.connect(self._emit)
        self.opacity.valueChanged.connect(self._emit)
        self.font.valueChanged.connect(self._emit)

    def _emit(self):
        self.changed.emit(self.theme.currentData(), self.opacity.value() / 100, self.font.value())


# ======================================================================= evals
EVALS = {
    "Speed & memory": "speed_eval.py",
    "Reasoning (56 Qs, 3 levels)": "reasoning_eval.py",
    "Long document (Sherlock)": "real_doc_eval.py",
    "Tool calling (17 tasks)": "tool_eval.py",
    "Invoice OCR": "ocr_eval.py",
}
COMPARE = [("_reasoning.json", "compare_reasoning.py"), ("_tools.json", "compare_tools.py"),
           ("_ocr.json", "compare_ocr.py"), ("_speed.json", "compare_speed.py"), (".json", "compare.py")]


class EvalsPanel(QWidget):
    def __init__(self, settings, context):
        """context() -> (base_url or None, api_model, model_label)"""
        super().__init__()
        self.s, self.context = settings, context
        self.proc = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        f = QFormLayout()
        self.dir = QLineEdit(settings.get("evals_dir", ""))
        self.dir.editingFinished.connect(lambda: settings.__setitem__("evals_dir", self.dir.text().strip()))
        f.addRow("Eval folder", browse_row(self.dir, "Eval folder", folder=True))
        self.test = QComboBox()
        for k in EVALS:
            self.test.addItem(k)
        f.addRow("Test", self.test)
        self.label = QLineEdit()
        self.label.setPlaceholderText("results name, e.g. lfm3 (default: from the model name)")
        f.addRow("Label", self.label)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText('optional, e.g. --timeout 300  or  --extra {"chat_template_kwargs":{...}}')
        f.addRow("Extra args", self.extra)
        lay.addLayout(f)
        row = QHBoxLayout()
        self.run_btn = QPushButton(" Run on loaded model")
        self.run_btn.setObjectName("primary")
        icons.set(self.run_btn, "play", "accent")
        self.stop_btn = QPushButton(" Stop")
        icons.set(self.stop_btn, "stop", "danger")
        self.stop_btn.setEnabled(False)
        cmp_btn = QPushButton(" Compare results…")
        icons.set(cmp_btn, "columns")
        self.run_btn.clicked.connect(self._run)
        self.stop_btn.clicked.connect(lambda: self.proc and self.proc.kill())
        cmp_btn.clicked.connect(self._compare)
        for b in (self.run_btn, self.stop_btn, cmp_btn):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(20000)
        lay.addWidget(self.console, 1)
        hint = QLabel("Runs the test scripts against the model loaded in ModelDeck and saves results to "
                      "<eval folder>/results. Run one test at a time; speed is most accurate on a freshly "
                      "loaded model.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

    @staticmethod
    def _python():
        """The interpreter for the test scripts. Inside a packaged .exe, sys.executable is ModelDeck itself."""
        if not getattr(sys, "frozen", False):
            return sys.executable
        import shutil
        return shutil.which("python") or shutil.which("python3") or shutil.which("py")

    def _start(self, script, args):
        d = self.dir.text().strip()
        if not os.path.isfile(os.path.join(d, script)):
            self.console.appendPlainText(f"error: {script} not found in {d}")
            return
        py = self._python()
        if not py:
            self.console.appendPlainText("error: the tests are Python scripts. Install Python 3 (python.org) and "
                                         "make sure 'python' is on PATH, then try again.")
            return
        import shlex
        self.proc = QProcess(self)
        self.proc.setWorkingDirectory(d)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self.console.insertPlainText(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")))
        self.proc.finished.connect(self._finished)
        full = [script] + args + shlex.split(self.extra.text()) if script.endswith("_eval.py") else [script] + args
        self.console.appendPlainText(f"\n$ python {' '.join(full)}\n")
        self.run_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.proc.start(py, ["-u"] + full)

    def _run(self):
        base, api_model, label = self.context()
        if not base:
            self.console.appendPlainText("error: load a model first (Model tab), then run a test.")
            return
        name = self.label.text().strip() or "".join(ch if ch.isalnum() else "_" for ch in label.split("/")[-1])[:40]
        self._start(EVALS[self.test.currentText()],
                    ["--url", base.rstrip("/") + "/v1/chat/completions", "--model", api_model, "--label", name])

    def _compare(self):
        d = os.path.join(self.dir.text().strip(), "results")
        files, _ = QFileDialog.getOpenFileNames(self, "Pick 2 or more result files of the same test", d, "JSON (*.json)")
        if len(files) < 2:
            return
        script = next(s for suffix, s in COMPARE if all(f.endswith(suffix) for f in files))
        self._start(script, files)

    def _finished(self, code, _status):
        self.console.appendPlainText(f"\n[exit code {code}]")
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)


# ======================================================================= log
class LogPanel(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        lay.addWidget(self.console, 1)
        row = QHBoxLayout()
        b = QPushButton(" Clear")
        icons.set(b, "trash")
        b.clicked.connect(self.console.clear)
        row.addStretch(1)
        row.addWidget(b)
        lay.addLayout(row)

    def append(self, line):
        self.console.appendPlainText(line)
