"""Chat transcript and input box."""
import html
import os
import re
import time

from PySide6.QtCore import QMimeData, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)

from .. import store
from ..recorder import MAX_SECONDS, Recorder
from . import icons

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)"
STYLE = {"code_bg": "#001a08", "code_border": "#1d6b2b", "dim": "#1fae3c", "link": "#39ff14"}
FENCE = re.compile(r"```([\w+#.-]*)[^\n]*\n(.*?)(?:```|\Z)", re.S)
MONO = "'JetBrains Mono', Menlo, Consolas, 'DejaVu Sans Mono', monospace"


def set_style(theme: dict):
    """Colours for code blocks, from the active theme."""
    bg = theme["input"] if not theme.get("light") else (243, 245, 249)
    STYLE.update(code_bg="#%02x%02x%02x" % tuple(bg), code_border=theme["border"], dim=theme["dim"],
                 link=theme["accent"])


def preview_file(code: str) -> str:
    """Write HTML/SVG code to a file in the app data folder so the browser can open it."""
    d = store.data_dir() / "previews"
    d.mkdir(exist_ok=True)
    ext = ".svg" if code.lstrip().lower().startswith("<svg") else ".html"
    path = d / (time.strftime("preview-%Y%m%d-%H%M%S") + ext)
    path.write_text(code, encoding="utf-8")
    return str(path)


def _prose_html(md: str) -> str:
    doc = QTextDocument()
    doc.setMarkdown(md)
    body = doc.toHtml()
    m = re.search(r"<body[^>]*>(.*)</body>", body, re.S)
    return m.group(1) if m else html.escape(md)


def to_html(md: str):
    """Markdown -> HTML with fenced code rendered as one block each (Qt's markdown splits them per line).
    Returns (html, code_blocks)."""
    out, codes, pos = [], [], 0
    for m in FENCE.finditer(md):
        if m.start() > pos:
            out.append(_prose_html(md[pos:m.start()]))
        lang, code = m.group(1), m.group(2).rstrip("\n")
        codes.append(code)
        i = len(codes) - 1
        head = code.lstrip()[:200].lower()
        previewable = lang.lower() in ("html", "htm", "svg", "xml") and ("<html" in head or "<!doctype" in head
                                                                          or "<svg" in head or "<body" in head
                                                                          or "<div" in head) \
            or head.startswith(("<!doctype html", "<html", "<svg"))
        preview = (f'&nbsp;&nbsp;&nbsp;<a href="preview:{i}" style="color:{STYLE["link"]}; text-decoration:none;">'
                   f'Preview</a>' if previewable else "")
        out.append(
            f'<table width="100%" cellspacing="0" cellpadding="8" border="0" bgcolor="{STYLE["code_bg"]}" '
            f'style="margin-top:6px; margin-bottom:6px; border: 1px solid {STYLE["code_border"]};"><tr><td>'
            f'<p style="margin:0 0 4px 0; color:{STYLE["dim"]}; font-size:small;">{html.escape(lang or "code")}'
            f'&nbsp;&nbsp;&nbsp;<a href="copy:{i}" style="color:{STYLE["link"]}; text-decoration:none;">Copy</a>{preview}</p>'
            f'<pre style="margin:0; font-family:{MONO}; white-space:pre-wrap;">{html.escape(code)}</pre></td></tr></table>')
        pos = m.end()
    if pos < len(md):
        out.append(_prose_html(md[pos:]))
    return "".join(out), codes
AUDIO_FILTER = "Audio (*.wav *.mp3 *.flac *.m4a *.ogg)"


class AutoBrowser(QTextBrowser):
    """Read-only markdown view that grows to fit its content (no inner scrollbar)."""

    def __init__(self):
        super().__init__()
        self.setObjectName("msgBody")
        self.setOpenLinks(False)                     # we handle links: copy:N and normal URLs
        self.anchorClicked.connect(self._link)
        self.codes = []
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(2)
        self.document().contentsChanged.connect(self._fit)

    def _fit(self):
        self.document().setTextWidth(self.viewport().width())
        self.setFixedHeight(int(self.document().size().height()) + 6)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def createMimeDataFromSelection(self):
        # Plain text + HTML only. Qt would also add "text/markdown", which it rebuilds line by line and
        # which other apps then paste as one code fence per line.
        src = super().createMimeDataFromSelection()
        md = QMimeData()
        md.setText(self.textCursor().selection().toPlainText())
        if src.hasHtml():
            md.setHtml(src.html())
        return md

    def _link(self, url: QUrl):
        if url.scheme() == "preview":
            i = int(url.toString().split(":", 1)[1])
            if 0 <= i < len(self.codes):
                QDesktopServices.openUrl(QUrl.fromLocalFile(preview_file(self.codes[i])))
                self.copied.emit("Opened preview")
        elif url.scheme() == "copy":
            i = int(url.path() or url.toString().split(":", 1)[1])
            if 0 <= i < len(self.codes):
                QGuiApplication.clipboard().setText(self.codes[i])
                self.copied.emit("Code copied")
        else:
            QDesktopServices.openUrl(url)

    copied = Signal(str)


class MessageWidget(QFrame):
    def __init__(self, role: str, theme_key: str, model_name: str = ""):
        super().__init__()
        self.role, self.content, self.reasoning = role, "", ""
        self.setObjectName("msgUser" if role == "user" else "msgModel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)
        hacker = theme_key == "hacker"
        if role == "user":
            text = "┌─[you@deck]─[~]$" if hacker else "You"
        else:
            text = f"└─> {model_name or 'model'}" if hacker else (model_name or "Model")
        self.header = QLabel(text)
        self.header.setObjectName("msgHeaderUser" if role == "user" else "msgHeaderModel")
        self.header.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy_btn = QPushButton()
        self.copy_btn.setObjectName("toggle")
        self.copy_btn.setToolTip("Copy this message (exact text, Markdown)")
        icons.set(self.copy_btn, "copy", "dim", 14)
        self.copy_btn.clicked.connect(self._copy_all)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self.header, 1)
        head.addWidget(self.copy_btn)
        self.attach = QWidget()
        self.attach_lay = QHBoxLayout(self.attach)
        self.attach_lay.setContentsMargins(0, 0, 0, 0)
        self.attach_lay.setSpacing(6)
        self.attach.hide()
        self.body = AutoBrowser()
        self.body.copied.connect(self._flash_copied)
        self.footer = QLabel()
        self.footer.setObjectName("msgFooter")
        self.footer.hide()
        lay.addLayout(head)
        lay.addWidget(self.attach)
        lay.addWidget(self.body)
        lay.addWidget(self.footer)

    def set_attachments(self, attachments):
        for a in attachments or []:
            ic = QLabel()
            icons.set(ic, "image" if a["kind"] == "image" else "mic", "dim", 14)
            name = QLabel(a["name"])
            name.setObjectName("dim")
            self.attach_lay.addWidget(ic)
            self.attach_lay.addWidget(name)
        if attachments:
            self.attach_lay.addStretch(1)
            self.attach.show()

    def render(self, streaming=False):
        md = ""
        if self.reasoning:
            md += "> *Thinking:* " + self.reasoning.strip().replace("\n", "\n> ") + "\n\n"
        md += self.content
        if streaming:
            md += " ▋"
        page, self.body.codes = to_html(md or ("▋" if streaming else ""))
        self.body.setHtml(page)

    def _copy_all(self):
        QGuiApplication.clipboard().setText(self.content)
        self._flash_copied("Copied")

    def _flash_copied(self, _msg=""):
        icons.set(self.copy_btn, "check", "accent", 14)
        self.copy_btn.setToolTip("Copied")
        QTimer.singleShot(1500, lambda: (icons.set(self.copy_btn, "copy", "dim", 14),
                                         self.copy_btn.setToolTip("Copy this message (exact text, Markdown)")))

    def set_footer(self, text, error=False):
        self.footer.setText(text)
        self.footer.setObjectName("error" if error else "msgFooter")
        self.footer.style().unpolish(self.footer)
        self.footer.style().polish(self.footer)
        self.footer.setVisible(bool(text))


class ChatView(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.container = QWidget()
        self.container.setObjectName("chatContainer")
        self.lay = QVBoxLayout(self.container)
        self.lay.setContentsMargins(8, 8, 12, 8)
        self.lay.setSpacing(10)
        self.lay.addStretch(1)
        self.setWidget(self.container)
        self.viewport().setAutoFillBackground(False)
        self.container.setAutoFillBackground(False)
        self._stick = True
        self.verticalScrollBar().rangeChanged.connect(self._on_range)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.empty = QLabel()
        self.empty.setObjectName("hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.lay.insertWidget(0, self.empty)

    def set_empty_text(self, text):
        self.empty.setTextFormat(Qt.TextFormat.PlainText)
        self.empty.setWordWrap("\n" not in text)       # never wrap ASCII art
        self.empty.setText(text)
        self.empty.setVisible(self.lay.count() <= 2)

    def _on_scroll(self, v):
        sb = self.verticalScrollBar()
        self._stick = v >= sb.maximum() - 40

    def _on_range(self, _min, mx):
        if self._stick:
            self.verticalScrollBar().setValue(mx)

    def add(self, w: QWidget):
        self.empty.hide()
        self.lay.insertWidget(self.lay.count() - 1, w)
        self._stick = True
        return w

    def clear(self):
        while self.lay.count() > 2:
            item = self.lay.takeAt(1)
            if item.widget():
                item.widget().deleteLater()
        self.empty.show()


class PromptEdit(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submit.emit()
            return
        super().keyPressEvent(e)


class InputBar(QWidget):
    send = Signal(str, list)     # text, attachments [{kind, path, name}]
    stop = Signal()
    notice = Signal(str)         # a message for the user (shown in the chat, not sent to the model)

    def __init__(self):
        super().__init__()
        self.attachments = []
        self.busy = False
        self.rec = Recorder()
        self.audio_check = lambda: (True, "")     # set by the window: can the loaded model take audio?
        self.rec_timer = QTimer(self, interval=150)
        self.rec_timer.timeout.connect(self._rec_tick)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(4)
        self.chips.addStretch(1)
        lay.addLayout(self.chips)
        row = QHBoxLayout()
        self.edit = PromptEdit()
        self.edit.setPlaceholderText("Message…  (Enter to send, Shift+Enter for a new line)")
        self.edit.setFixedHeight(72)
        self.edit.submit.connect(self._submit)
        col = QVBoxLayout()
        self.btn_img = QPushButton(" Image")
        icons.set(self.btn_img, "image")
        self.btn_img.setToolTip("Attach an image (for vision models)")
        self.btn_aud = QPushButton(" Record")
        icons.set(self.btn_aud, "mic")
        self.btn_aud.setToolTip("Record a voice message. Click again (or Send) to send it; Esc cancels.\n"
                                "Needs a model that takes audio, such as LFM3-Omni.")
        self.btn_send = QPushButton(" Send")
        self.btn_send.setObjectName("primary")
        icons.set(self.btn_send, "send", "accent")
        self.btn_img.clicked.connect(lambda: self._pick("image"))
        self.btn_aud.clicked.connect(self.toggle_record)
        self.btn_send.clicked.connect(self._submit)
        QShortcut(QKeySequence("Escape"), self, activated=self.cancel_record,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for b in (self.btn_img, self.btn_aud):
            col.addWidget(b)
        row.addWidget(self.edit, 1)
        row.addLayout(col)
        row.addWidget(self.btn_send)
        lay.addLayout(row)
        self.level = QProgressBar()
        self.level.setObjectName("level")
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setFixedHeight(4)
        self.level.hide()
        lay.addWidget(self.level)

    # ---------------- voice messages ----------------
    def toggle_record(self):
        if self.rec.recording:
            self.finish_record()
            return
        if self.busy:
            self.notice.emit("Wait for the current answer to finish (or stop it) before recording.")
            return
        ok, msg = self.audio_check()
        if not ok:
            self.notice.emit(msg)
            return
        try:
            self.rec.start()
        except Exception as e:
            self.notice.emit(f"Could not start recording: {e}")
            return
        self.btn_aud.setObjectName("danger")
        icons.set(self.btn_aud, "stop", "danger")
        self.btn_aud.style().unpolish(self.btn_aud)
        self.btn_aud.style().polish(self.btn_aud)
        self.level.show()
        self.rec_timer.start()
        self._rec_tick()

    def _rec_tick(self):
        s = int(self.rec.seconds)
        self.btn_aud.setText(f" Stop {s // 60}:{s % 60:02d}")
        self.level.setValue(int(self.rec.level * 100))
        if s >= MAX_SECONDS:
            self.finish_record()

    def _reset_record_button(self):
        self.rec_timer.stop()
        self.level.hide()
        self.btn_aud.setText(" Record")
        self.btn_aud.setObjectName("")
        icons.set(self.btn_aud, "mic")
        self.btn_aud.style().unpolish(self.btn_aud)
        self.btn_aud.style().polish(self.btn_aud)

    def cancel_record(self):
        if self.rec.recording:
            self.rec.cancel()
            self._reset_record_button()
            self.notice.emit("Recording cancelled.")

    def finish_record(self, send=True):
        if not self.rec.recording:
            return
        path = str(store.attachments_dir() / time.strftime("voice-%Y%m%d-%H%M%S.wav"))
        path, duration, silent = self.rec.stop(path)
        self._reset_record_button()
        if duration < 0.5:
            os.remove(path)
            self.notice.emit("That recording was too short. Click Record, speak, then click Stop.")
            return
        if silent:
            os.remove(path)
            self.notice.emit("No sound was captured. If macOS blocked the microphone, allow it in System Settings "
                             "→ Privacy & Security → Microphone (for the app you started ModelDeck from), then "
                             "restart ModelDeck.")
            return
        s = int(round(duration))
        voice = {"kind": "audio", "path": path, "name": f"Voice message ({s // 60}:{s % 60:02d})", "stored": True}
        if send:
            self.attachments.append(voice)
            self._submit()

    def _pick(self, kind):
        path, _ = QFileDialog.getOpenFileName(self, f"Attach {kind}", os.path.expanduser("~"),
                                              IMAGE_FILTER if kind == "image" else AUDIO_FILTER)
        if path:
            self.add_attachment(kind, path)

    def add_attachment(self, kind, path):
        a = {"kind": kind, "path": path, "name": os.path.basename(path)}
        self.attachments.append(a)
        chip = QPushButton(" " + a["name"])
        chip.setObjectName("chip")
        chip.setToolTip("Remove this attachment")
        chip.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        icons.set(chip, "image" if kind == "image" else "mic", "dim", 13)
        chip.clicked.connect(lambda _=False, c=chip, att=a: self._remove(c, att))
        self.chips.insertWidget(self.chips.count() - 1, chip)

    def _remove(self, chip, a):
        if a in self.attachments:
            self.attachments.remove(a)
        chip.deleteLater()

    def _submit(self):
        if self.rec.recording:             # Send while recording: stop and send the voice message
            self.finish_record()
            return
        if self.busy:
            return
        text = self.edit.toPlainText().strip()
        if not text and not self.attachments:
            return
        atts = list(self.attachments)
        self.edit.clear()
        self.attachments.clear()
        while self.chips.count() > 1:
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.send.emit(text, atts)

    def set_busy(self, busy: bool):
        self.busy = busy
        try:
            self.btn_send.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        if busy:
            self.btn_send.setText(" Stop")
            self.btn_send.setObjectName("danger")
            icons.set(self.btn_send, "stop", "danger")
            self.btn_send.clicked.connect(self.stop.emit)
        else:
            self.btn_send.setText(" Send")
            self.btn_send.setObjectName("primary")
            icons.set(self.btn_send, "send", "accent")
            self.btn_send.clicked.connect(self._submit)
        self.btn_send.style().unpolish(self.btn_send)
        self.btn_send.style().polish(self.btn_send)


def stats_text(s: dict) -> str:
    if not s:
        return ""
    bits = []
    if s.get("tok_s"):
        bits.append(f"{s['tok_s']} tok/s")
    if s.get("completion_tokens"):
        bits.append(f"{s['completion_tokens']} tokens")
    if s.get("ttft_s") is not None:
        bits.append(f"first token {s['ttft_s']}s")
    if s.get("total_s") is not None:
        bits.append(f"total {s['total_s']}s")
    if s.get("prompt_tokens"):
        bits.append(f"prompt {s['prompt_tokens']} tok")
    if s.get("peak_mem_gb"):
        bits.append(f"peak {s['peak_mem_gb']:.1f} GB")
    if s.get("finish_reason") == "length":
        bits.append("stopped at max tokens")
    if s.get("cancelled"):
        bits.append("stopped by you")
    if s.get("context_dropped"):
        bits.append(f"{s['context_dropped']} older messages not sent (context budget)")
    return " · ".join(bits) + "   " + time.strftime("%H:%M")
