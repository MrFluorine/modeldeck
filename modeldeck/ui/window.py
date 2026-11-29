"""Main window: model panel + chats (left), chat/evals/log (centre), prompt/params/presets/look (right)."""
import json
import sys
import time

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QPushButton, QScrollArea, QSizeGrip, QSplitter, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import store
from .. import context
from ..client import ChatWorker
from ..server import ServerManager
from ..sysstats import snapshot
from . import chat as chatmod
from .chat import ChatView, InputBar, MessageWidget, stats_text
from .panels import (ChatsPanel, EvalsPanel, LogPanel, LookPanel, MemoryPanel, ModelPanel, ParamsPanel,
                     PresetsPanel, PromptPanel)
from . import icons
from .docking import DockTabWidget, DropZone
from .sysmon import SystemPanel
from .theme import THEMES, stylesheet


def scrollable(widget):
    """Let a side panel scroll vertically instead of forcing the window taller."""
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.Shape.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sa.setWidget(widget)
    sa.viewport().setAutoFillBackground(False)
    widget.setAutoFillBackground(False)
    return sa


def compact(root):
    """Stop long texts (model names, paths) from forcing the window wider than the screen."""
    for cb in root.findChildren(QComboBox):
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(6)
    for le in root.findChildren(QLineEdit):
        le.setMinimumWidth(60)
        le.setCursorPosition(0)              # show the start of long paths, not the end
        le.editingFinished.connect(lambda le=le: le.setCursorPosition(0))

BANNER = r"""
 __  __           _      _ ____            _
|  \/  | ___   __| | ___| |  _ \  ___  ___| | __
| |\/| |/ _ \ / _` |/ _ \ | | | |/ _ \/ __| |/ /
| |  | | (_) | (_| |  __/ | |_| |  __/ (__|   <
|_|  |_|\___/ \__,_|\___|_|____/ \___|\___|_|\_\
"""


class TitleBar(QWidget):
    """Used in frameless (hacker) mode: drag to move, double-click to maximise."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("titleBar")
        self.setFixedHeight(34)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(12, 0, 6, 0)
        logo = QLabel()
        icons.set(logo, "logo", "accent", 16)
        self.title = QLabel("MODELDECK")
        self.title.setObjectName("title")
        self.status_icon = QLabel()
        icons.set_state(self.status_icon, "idle", 10)
        self.status = QLabel("")
        self.status.setObjectName("dim")
        self.lay.addWidget(logo)
        self.lay.addSpacing(4)
        self.lay.addWidget(self.title)
        self.lay.addSpacing(14)
        self.lay.addWidget(self.status_icon)
        self.lay.addWidget(self.status, 1)
        self.toggles = []
        for name, tip in (("sidebar-left", "Show/hide left panel  (Ctrl/⌘+B)"),
                          ("sidebar-right", "Show/hide right panel  (Ctrl/⌘+Alt+B)")):
            b = QPushButton()
            b.setObjectName("toggle")
            b.setToolTip(tip)
            icons.set(b, name, "dim", 16)
            self.lay.addWidget(b)
            self.toggles.append(b)
        self.lay.addSpacing(6)
        self.buttons = []
        for name, slot, tip, role in (("minus", win.showMinimized, "Minimise", "dim"),
                                      ("maximize", self._toggle_max, "Maximise", "dim"),
                                      ("x", win.close, "Close", "danger")):
            b = QPushButton()
            b.setObjectName("winClose" if name == "x" else "winBtn")
            b.setFlat(True)
            b.setToolTip(tip)
            icons.set(b, name, role, 14)
            b.clicked.connect(slot)
            self.lay.addWidget(b)
            self.buttons.append(b)

    def set_native_controls(self, native: bool):
        """macOS: the system draws the traffic lights at the left, so leave room and hide our buttons."""
        self.lay.setContentsMargins(80 if native else 12, 0, 6, 0)
        self.setFixedHeight(30 if native else 34)
        for b in self.buttons:
            b.setVisible(not native)

    def _toggle_max(self):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        self._toggle_max()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = store.load_settings()
        self.presets = store.load_presets()
        self.conv = store.new_conversation()
        self.worker = None
        self.current_msg = None
        self.server = ServerManager(self)
        self.setWindowTitle("ModelDeck")
        self.resize(1360, 860)
        self._save_timer = QTimer(self, singleShot=True, interval=600)
        self._save_timer.timeout.connect(lambda: store.save_settings(self.s))

        # ---------- layout ----------
        self.root = QWidget()
        self.root.setObjectName("root")
        outer = QVBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.titlebar = TitleBar(self)
        outer.addWidget(self.titlebar)

        self.model_panel = ModelPanel(self.s)
        self.chats_panel = ChatsPanel()
        left = self.left_tabs = QTabWidget()
        left.addTab(scrollable(self.model_panel), "Model")
        left.addTab(self.chats_panel, "Chats")
        icons.tab(left, 0, "cpu")
        icons.tab(left, 1, "history")

        self.chat = ChatView()
        self.input = InputBar()
        chat_page = QWidget()
        cl = QVBoxLayout(chat_page)
        cl.setContentsMargins(6, 6, 6, 6)
        cl.addWidget(self.chat, 1)
        cl.addWidget(self.input)
        self.evals_panel = EvalsPanel(self.s, self._eval_context)
        self.log_panel = LogPanel()
        self.sys_panel = SystemPanel(self.server.pid)
        self.center = DockTabWidget()
        self.center.add_page(chat_page, "Chat", "message", dockable=False)
        self.center.add_page(self.sys_panel, "System", "activity")
        self.center.add_page(self.evals_panel, "Evals", "flask")
        self.center.add_page(self.log_panel, "Server log", "terminal")
        self.page_order = [chat_page, self.sys_panel, self.evals_panel, self.log_panel]
        self.right_dock = DockTabWidget()
        self.right_dock.hide()
        self.drop_zone = DropZone()
        self.drop_zone.hide()

        self.prompt_panel = PromptPanel(self.s["system_prompt"])
        self.params_panel = ParamsPanel(self.s)
        self.presets_panel = PresetsPanel(self.presets)
        self.look_panel = LookPanel(self.s["theme"], self.s["opacity"], self.s["font_size"])
        self.memory = store.load_memory()
        self.memory_panel = MemoryPanel(self.memory, self.s.get("memory_enabled", True))
        right = self.right_tabs = QTabWidget()
        right.addTab(self.prompt_panel, "Prompt")
        right.addTab(scrollable(self.params_panel), "Params")
        right.addTab(self.presets_panel, "Presets")
        right.addTab(self.memory_panel, "Memory")
        right.addTab(scrollable(self.look_panel), "Look")
        for i, name in enumerate(("file-text", "sliders", "bookmark", "brain", "palette")):
            icons.tab(right, i, name, size=17)
            right.setTabToolTip(i, right.tabText(i))     # icon-only tabs: the name shows on hover
            right.setTabText(i, "")

        split = QSplitter(Qt.Orientation.Horizontal)
        for w in (left, self.center, self.right_dock, self.drop_zone, right):
            split.addWidget(w)
        for i, f in enumerate((0, 1, 1, 0, 0)):
            split.setStretchFactor(i, f)
        split.setCollapsible(1, False)
        split.splitterMoved.connect(self._splitter_moved)
        self.split = split
        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(6, 6, 6, 0)
        bl.addWidget(split)
        outer.addWidget(body, 1)

        status = QWidget()
        status.setObjectName("statusBar")
        sl = QHBoxLayout(status)
        sl.setContentsMargins(6, 3, 4, 3)
        self.tg_left = QPushButton()
        self.tg_left.setObjectName("toggle")
        self.tg_left.setToolTip("Show/hide left panel  (Ctrl/⌘+B)")
        icons.set(self.tg_left, "sidebar-left", "dim", 15)
        sl.addWidget(self.tg_left)
        sl.addSpacing(4)
        self.st_icon = QLabel()
        icons.set_state(self.st_icon, "idle", 10)
        sl.addWidget(self.st_icon)
        self.st_server = QLabel("no model")
        self.st_speed = QLabel("")
        self.st_speed.setObjectName("dim")
        self.st_mem = QLabel("")
        self.st_mem.setObjectName("dim")
        sl.addWidget(self.st_server)
        sl.addSpacing(16)
        sl.addWidget(self.st_speed, 1)
        sl.addWidget(self.st_mem)
        self.tg_right = QPushButton()
        self.tg_right.setObjectName("toggle")
        self.tg_right.setToolTip("Show/hide right panel  (Ctrl/⌘+Alt+B)")
        icons.set(self.tg_right, "sidebar-right", "dim", 15)
        sl.addWidget(self.tg_right)
        self.grip = QSizeGrip(status)
        sl.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        outer.addWidget(status)
        self.setCentralWidget(self.root)

        # ---------- wiring ----------
        self.model_panel.loadRequested.connect(self._load_model)
        self.model_panel.unloadRequested.connect(self.server.stop)
        self.model_panel.optionsChanged.connect(self._save_soon)
        self.model_panel.backendChanged.connect(lambda _: self._save_soon())
        self.server.stateChanged.connect(self._on_server_state)
        self.server.logLine.connect(self.log_panel.append)
        self.chats_panel.newRequested.connect(self._new_chat)
        self.chats_panel.openRequested.connect(self._open_chat)
        self.chats_panel.deleteRequested.connect(self._delete_chat)
        self.chats_panel.exportRequested.connect(self._export_chat)
        self.prompt_panel.changed.connect(self._prompt_changed)
        self.params_panel.changed.connect(self._save_soon)
        self.presets_panel.saveRequested.connect(self._save_preset)
        self.presets_panel.applyRequested.connect(self._apply_preset)
        self.presets_panel.changed.connect(store.save_presets)
        self.look_panel.changed.connect(self._look_changed)
        self.memory_panel.changed.connect(self._memory_changed)
        self.input.send.connect(self._send)
        self.input.stop.connect(lambda: self.worker and self.worker.cancel())
        self.input.notice.connect(self._note)
        self.input.audio_check = self._can_take_audio
        for b in (self.tg_left, self.titlebar.toggles[0]):
            b.clicked.connect(self.toggle_left)
        for b in (self.tg_right, self.titlebar.toggles[1]):
            b.clicked.connect(self.toggle_right)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self.toggle_left)
        QShortcut(QKeySequence("Ctrl+Alt+B"), self, activated=self.toggle_right)
        for tabs in (self.center, self.right_dock):
            tabs.dragStarted.connect(self._tab_drag_started)
            tabs.dragFinished.connect(self.drop_zone.hide)
        self.right_dock.pagesChanged.connect(self._dock_changed)
        self.drop_zone.dropped.connect(self._dock_page)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._new_chat)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.input.edit.setFocus())
        QShortcut(QKeySequence(QKeySequence.StandardKey.FullScreen), self, activated=self.toggle_fullscreen)
        if sys.platform != "darwin":
            QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)

        self.stats_timer = QTimer(self, interval=2000)
        self.stats_timer.timeout.connect(self._update_mem)
        self.stats_timer.start()

        compact(self)
        if self.s.get("geometry"):
            self.restoreGeometry(QByteArray.fromBase64(self.s["geometry"].encode()))
        self._fit_to_screen(first_run=not self.s.get("geometry"))
        self._apply_theme(initial=True)
        self._restore_layout()
        self._reload_chats()
        self._show_empty()
        self.model_panel.refresh()
        self._update_mem()

    def toggle_fullscreen(self):
        """macOS: native full screen in its own Space. Elsewhere: full screen over the current display."""
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ================================================================ screen fit
    def _fit_to_screen(self, first_run=False):
        """Keep the whole window on the screen it is on; on first run, size it to ~90% of that screen."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        if first_run:
            w, h = int(avail.width() * 0.92), int(avail.height() * 0.9)
        else:
            w, h = min(self.width(), avail.width() - 16), min(self.height(), avail.height() - 16)
        self.resize(max(w, 640), max(h, 480))
        geo = self.frameGeometry()
        if first_run or not avail.contains(geo):
            geo.moveCenter(avail.center())
            geo.moveTop(max(avail.top() + 8, geo.top()))
            self.move(geo.topLeft())
        side = max(220, min(320, int(self.width() * 0.22)))
        self.split.setSizes([side, max(400, self.width() - 2 * side), 0, 0, side])

    # ================================================================ panels & docking
    def _panel_open(self, w):
        return w.isVisible() and self.split.sizes()[self.split.indexOf(w)] > 0

    def toggle_left(self):
        self._set_panel(self.left_tabs, not self._panel_open(self.left_tabs))

    def toggle_right(self):
        self._set_panel(self.right_tabs, not self._panel_open(self.right_tabs))

    def _set_panel(self, w, show):
        sizes = self.split.sizes()
        i = self.split.indexOf(w)
        if show:
            w.show()
            sizes[i] = int(w.property("lastWidth") or 300)
            sizes[1] = max(380, sizes[1] - sizes[i])
            self.split.setSizes(sizes)
            if w is self.right_tabs:
                self._undock_all()          # docked tabs go back to the centre when settings return
        else:
            if sizes[i] > 0:
                w.setProperty("lastWidth", sizes[i])
            w.hide()
        self._sync_toggles()
        self._save_layout()

    def _splitter_moved(self, *_):
        # dragging a divider all the way closed counts as collapsing that panel
        for w in (self.left_tabs, self.right_tabs):
            if w.isVisible() and self.split.sizes()[self.split.indexOf(w)] == 0:
                w.hide()
        self._sync_toggles()
        self._save_layout()

    def _sync_toggles(self):
        for b, w in ((self.tg_left, self.left_tabs), (self.titlebar.toggles[0], self.left_tabs),
                     (self.tg_right, self.right_tabs), (self.titlebar.toggles[1], self.right_tabs)):
            name = "sidebar-left" if w is self.left_tabs else "sidebar-right"
            icons.set(b, name, "accent" if w.isVisible() else "dim", b.iconSize().width() or 15)

    def _tab_drag_started(self):
        # Offer the right edge as a dock target only while the settings panel is collapsed.
        if not self.right_tabs.isVisible() and self.right_dock.count() == 0:
            self.drop_zone.show()
            sizes = self.split.sizes()
            sizes[3] = 150
            sizes[1] = max(380, sizes[1] - 150)
            self.split.setSizes(sizes)

    def _dock_page(self, page):
        self.drop_zone.hide()
        self.right_dock.receive(page)

    def _dock_changed(self):
        if self.right_dock.count() == 0:
            self.right_dock.hide()
        elif not self.right_dock.isVisible():
            self.right_dock.show()
            QTimer.singleShot(0, self._split_centre_and_dock)   # after Qt has laid out the newly shown pane
        self._save_layout()

    def _split_centre_and_dock(self):
        sizes = self.split.sizes()
        total = sizes[1] + sizes[2] + sizes[3]
        sizes[1] = int(total * 0.55)
        sizes[2], sizes[3] = total - sizes[1], 0
        self.split.setSizes(sizes)

    def _undock_all(self):
        for page in self.right_dock.pages():
            # back to its original place in the centre tab order
            order = [p for p in self.page_order if self.center.indexOf(p) >= 0 or p is page]
            self.center.receive(page, order.index(page))
        self.center.setCurrentIndex(0)

    def _save_layout(self):
        self.s["layout"] = {"left_open": self.left_tabs.isVisible(), "right_open": self.right_tabs.isVisible(),
                            "docked": [p.property("tabTitle") for p in self.right_dock.pages()]}
        self._save_soon()

    def _restore_layout(self):
        lay = self.s.get("layout") or {}
        if lay.get("left_open") is False:
            self._set_panel(self.left_tabs, False)
        if lay.get("right_open") is False:
            self._set_panel(self.right_tabs, False)
            by_title = {p.property("tabTitle"): p for p in self.page_order}
            for title in lay.get("docked", []):
                if title in by_title and by_title[title].property("dockable"):
                    self.right_dock.receive(by_title[title])
            self.center.setCurrentIndex(0)
        self._sync_toggles()

    # ================================================================ theme
    def _apply_theme(self, initial=False):
        t = THEMES[self.s["theme"]]
        mac = sys.platform == "darwin"
        # See-through needs a frameless window on Windows/Linux; on macOS any theme can be see-through.
        see_through = t["translucent"] and (mac or t["frameless"])
        icons.recolor(t)
        chatmod.set_style(t)
        tick_bg = t["bg"] if not t.get("light") else (255, 255, 255)
        tick = icons.write_png("check", "#%02x%02x%02x" % tuple(tick_bg), 13,
                               str(store.data_dir() / f"tick_{self.s['theme']}.png")).replace("\\", "/")
        self.setStyleSheet(stylesheet(self.s["theme"], self.s["opacity"], self.s["font_size"], see_through, tick))
        was_visible = self.isVisible()
        custom_bar = t["frameless"] or (mac and see_through)
        if custom_bar and mac:
            # Real macOS window (traffic lights, full screen in its own Space, native resize) with our
            # see-through content drawn underneath a transparent title bar.
            flags = (Qt.WindowType.Window | Qt.WindowType.MaximizeUsingFullscreenGeometryHint |
                     Qt.WindowType.NoTitleBarBackgroundHint)
        elif t["frameless"]:
            flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        else:
            flags = Qt.WindowType.Window
        if initial or self.windowFlags() != flags or \
                self.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) != see_through:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, see_through)
            self.root.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, not (custom_bar and mac))
            self.setWindowFlags(flags)
            if was_visible:
                self.show()
        self.sys_panel.set_theme(t)
        self.titlebar.setVisible(custom_bar)
        self.titlebar.set_native_controls(mac)
        self.grip.setVisible(t["frameless"] and not mac)
        self._show_empty()

    def _look_changed(self, theme, opacity, font):
        rebuild = theme != self.s["theme"]
        self.s.update(theme=theme, opacity=opacity, font_size=font)
        self._apply_theme()
        if rebuild:
            self._render_conversation()      # headers and code-block colours differ between themes
        self._save_soon()

    def _show_empty(self):
        if self.s["theme"] == "hacker":
            lines = BANNER.strip("\n").splitlines()
            width = max(len(line) for line in lines)
            # equal-width lines stay aligned when each line is centred
            self.chat.set_empty_text("\n".join(line.ljust(width) for line in lines) +
                                     "\n\n> load a model on the left, then type below_")
        else:
            self.chat.set_empty_text("Load a model on the left, then start chatting.")

    # ================================================================ server
    def _load_model(self, model):
        backend = self.model_panel.backend_obj()
        self.log_panel.append(f"\n===== {time.strftime('%H:%M:%S')} load {model} ({backend.label}) =====")
        self._save_soon()
        self.server.start(backend, model)

    def _on_server_state(self, state, msg):
        self.model_panel.set_state(state, msg)
        short = msg.splitlines()[0] if msg else state
        icons.set_state(self.st_icon, state, 10)
        icons.set_state(self.titlebar.status_icon, state, 10)
        self.st_server.setText(short)
        self.titlebar.status.setText(short)
        if state == "crashed":
            self.log_panel.append(f"error: {msg}")
            QMessageBox.warning(self, "Model server stopped", msg[:1500])

    def _eval_context(self):
        if self.server.state != "ready":
            return None, None, ""
        return self.server.base_url, self.server.api_model, self.server.model

    # ================================================================ chat
    # ================================================================ memory
    def _memory_changed(self, facts, enabled):
        self.memory = facts
        self.s["memory_enabled"] = enabled
        store.save_memory(facts)
        self._save_soon()

    def _note(self, text):
        """A local message from ModelDeck itself (not sent to the model, not saved in the chat)."""
        w = self.chat.add(MessageWidget("assistant", self.s["theme"], "modeldeck"))
        w.content = text
        w.render()

    def _command(self, text):
        cmd, _, arg = text.partition(" ")
        arg = arg.strip()
        if cmd == "/remember" and arg:
            self.memory = store.add_memory(arg)
            self.memory_panel.reload(self.memory)
            self._note(f"Saved to memory: *{arg}*" + ("" if self.s.get("memory_enabled", True) else
                                                      "  (memory is switched off in the Memory tab)"))
        elif cmd == "/forget" and arg:
            facts = self.memory
            idx = int(arg) - 1 if arg.isdigit() else next(
                (i for i, f in enumerate(facts) if arg.lower() in f["text"].lower()), -1)
            if 0 <= idx < len(facts):
                gone = facts.pop(idx)["text"]
                store.save_memory(facts)
                self.memory_panel.reload(facts)
                self._note(f"Forgot: *{gone}*")
            else:
                self._note(f"No memory matches “{arg}”. Type /memory to see the list.")
        elif cmd == "/memory":
            facts = self.memory
            self._note("**Memory** (" + ("on" if self.s.get("memory_enabled", True) else "off") + ")\n\n" +
                       ("\n".join(f"{i + 1}. {f['text']}" for i, f in enumerate(facts)) or "_empty_"))
        else:
            self._note("Commands: `/remember <fact>`, `/forget <number or text>`, `/memory`")

    def _can_take_audio(self):
        if self.server.state != "ready":
            return False, "Load a model first (Model tab), then record."
        info = next((m for m in self.model_panel.models if m.id == self.server.model), None)
        if info is not None and not info.audio:
            return False, (f"{self._short_model()} doesn't take audio input. Load an audio model such as "
                           "LiquidAI/LFM3-Omni-2B-MLX-4bit to send voice messages.")
        return True, ""

    def _context_budget(self):
        if self.server.backend and self.server.backend.key == "llamacpp":
            return int(self.s["backend_options"]["llamacpp"].get("ctx") or 8192)
        return int(self.s.get("context_tokens", 8192))

    def _send(self, text, attachments):
        if text.startswith("/") and not attachments and text.split(" ")[0] in ("/remember", "/forget", "/memory", "/help"):
            self._command(text)
            return
        if self.server.state != "ready":
            QMessageBox.information(self, "No model loaded", "Load a model first (Model tab on the left).")
            self.input.edit.setPlainText(text)
            return
        stored = [{"kind": a["kind"], "name": a["name"],
                   "path": a["path"] if a.get("stored") else store.store_attachment(a["path"])} for a in attachments]
        if not self.conv["messages"]:
            self.conv["title"] = (text or attachments[0]["name"])[:48]
        self.conv.update(backend=self.server.backend.key, model=self.server.model,
                         system_prompt=self.s["system_prompt"], params=dict(self.s["params"]))
        self.conv["messages"].append({"role": "user", "content": text, "attachments": stored})
        um = self.chat.add(MessageWidget("user", self.s["theme"]))
        um.content = text
        um.set_attachments(stored)
        um.render()

        system = context.system_with_memory(self.s["system_prompt"], self.memory, self.s.get("memory_enabled", True))
        msgs, self._ctx_info = context.build_messages(
            system, self.conv["messages"], self._context_budget(), int(self.s["params"]["max_tokens"]),
            float(self.s.get("token_ratio", context.DEFAULT_RATIO)), bool(self.s.get("latest_media_only", True)))
        body = {"model": self.server.api_model, "messages": msgs, "stream": True,
                "stream_options": {"include_usage": True}}
        body.update(self.server.backend.map_params(self.s["params"]))
        try:
            body.update(json.loads(self.s.get("extra_json") or "{}"))
        except ValueError:
            pass

        self.current_msg = self.chat.add(MessageWidget("assistant", self.s["theme"], self._short_model()))
        self.current_msg.render(streaming=True)
        self._dirty = False
        self._render_timer = QTimer(self, interval=60)
        self._render_timer.timeout.connect(self._flush_render)
        self._render_timer.start()
        self.worker = ChatWorker(self.server.base_url, body, self)
        self.worker.delta.connect(self._on_delta)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self.worker.deleteLater)
        self._t0 = time.perf_counter()
        self._ntok = 0
        self.input.set_busy(True)
        self.worker.start()

    def _short_model(self):
        m = self.server.model or "model"
        return m.replace("\\", "/").split("/")[-1]

    def _on_delta(self, kind, text):
        if kind == "reasoning":
            self.current_msg.reasoning += text
        else:
            self.current_msg.content += text
        self._ntok += 1
        self._dirty = True
        el = time.perf_counter() - self._t0
        self.st_speed.setText(f"generating… {self._ntok} tokens · {self._ntok / el:.1f} tok/s" if el > 0 else "")

    def _flush_render(self):
        if self._dirty and self.current_msg:
            self._dirty = False
            self.current_msg.render(streaming=True)

    def _finish_stream(self):
        self._render_timer.stop()
        self.input.set_busy(False)
        self.worker = None

    def _on_done(self, stats):
        self._finish_stream()
        m = self.current_msg
        m.render()
        info = getattr(self, "_ctx_info", {}) or {}
        stats["context_dropped"] = info.get("dropped", 0)
        self.s["token_ratio"] = context.calibrate(float(self.s.get("token_ratio", context.DEFAULT_RATIO)),
                                                  stats.get("prompt_tokens"), info.get("text_chars", 0),
                                                  info.get("media_tokens", 0))
        m.set_footer(stats_text(stats))
        self.conv["messages"].append({"role": "assistant", "content": m.content, "reasoning": m.reasoning,
                                      "stats": stats})
        store.save_conversation(self.conv)
        self._reload_chats()
        bits = [f"last: {stats['tok_s']} tok/s" if stats.get("tok_s") else "",
                f"first token {stats['ttft_s']}s" if stats.get("ttft_s") is not None else "",
                f"{stats['completion_tokens']} tokens" if stats.get("completion_tokens") else ""]
        self.st_speed.setText(" · ".join(b for b in bits if b))

    def _on_failed(self, err):
        self._finish_stream()
        m = self.current_msg
        m.render()
        m.set_footer(f"Error: {err}", error=True)
        self.st_speed.setText("request failed")
        # keep the user message in history; drop nothing so the user can retry

    def _render_conversation(self):
        self.chat.clear()
        for msg in self.conv["messages"]:
            w = MessageWidget(msg["role"], self.s["theme"],
                              (self.conv.get("model") or "").replace("\\", "/").split("/")[-1])
            w.content = msg.get("content", "")
            w.reasoning = msg.get("reasoning", "")
            w.set_attachments(msg.get("attachments") or [])
            w.render()
            if msg.get("stats"):
                w.set_footer(stats_text(msg["stats"]))
            self.chat.add(w)
        if not self.conv["messages"]:
            self._show_empty()

    # ================================================================ history
    def _reload_chats(self):
        self.chats_panel.reload(store.list_conversations(), self.conv["id"])

    def _new_chat(self):
        if self.worker:
            return
        self.conv = store.new_conversation()
        self._render_conversation()
        self._reload_chats()

    def _open_chat(self, cid):
        if self.worker:
            return
        c = store.load_conversation(cid)
        if c:
            self.conv = c
            self._render_conversation()
            if c.get("system_prompt"):
                self.prompt_panel.set_text(c["system_prompt"])

    def _delete_chat(self, cid):
        if QMessageBox.question(self, "Delete chat", "Delete this chat permanently?") != QMessageBox.StandardButton.Yes:
            return
        store.delete_conversation(cid)
        if cid == self.conv["id"]:
            self._new_chat()
        self._reload_chats()

    def _export_chat(self, cid):
        c = store.load_conversation(cid)
        if not c:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export chat", f"{c['title'][:40]}.md", "Markdown (*.md)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(store.export_markdown(c))

    # ================================================================ prompt / presets
    def _prompt_changed(self, text):
        self.s["system_prompt"] = text
        self._save_soon()

    def _save_preset(self, name):
        p = {"name": name, "backend": self.model_panel.key(), "model": self.model_panel.current_model(),
             "system_prompt": self.s["system_prompt"], "params": dict(self.s["params"]),
             "extra_json": self.s.get("extra_json", "{}")}
        self.presets[:] = [x for x in self.presets if x["name"] != name] + [p]
        store.save_presets(self.presets)
        self.presets_panel.reload()

    def _apply_preset(self, p):
        i = self.model_panel.backend.findData(p.get("backend"))
        if i >= 0:
            self.model_panel.backend.setCurrentIndex(i)
        self.model_panel.model.setEditText(p.get("model", ""))
        self.s["model"] = p.get("model", "")
        self.prompt_panel.set_text(p.get("system_prompt", ""))
        self.params_panel.load(p.get("params", {}), p.get("extra_json", "{}"))
        self.st_speed.setText(f"preset '{p['name']}' applied: press Load to start its model")

    # ================================================================ misc
    def _update_mem(self):
        s = snapshot(self.server.pid())
        txt = f"RAM {s['ram_used_gb']:.1f}/{s['ram_total_gb']:.0f} GB · swap {s['swap_used_gb']:.1f} GB"
        if s["server_gb"]:
            txt += f" · server {s['server_gb']:.1f} GB"
        self.st_mem.setText(txt)

    def _save_soon(self):
        self._save_timer.start()

    def closeEvent(self, e):
        self.stats_timer.stop()
        self.sys_panel.shutdown()
        if self.worker:
            self.worker.cancel()
            self.worker.wait(3000)
        self.s["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        store.save_settings(self.s)
        self.server.shutdown()
        super().closeEvent(e)
