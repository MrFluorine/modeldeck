"""Inline SVG line icons (24x24, stroke-based), recoloured to match the active theme.

Usage:
    icons.set(button, "send")                 # QPushButton / QToolButton
    icons.set(label, "check-circle", "accent", size=14)
    icons.tab(tab_widget, index, "cpu")
    icons.recolor(theme_dict)                 # call after a theme change
"""
from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QLabel, QTabWidget

PATHS = {
    "logo": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M6 9l3 3-3 3"/><path d="M11 15h6"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="M21 15l-5-5L5 21"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><path d="M12 19v3"/>',
    "send": '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    "play": '<path d="M7 4l13 8-13 8z"/>',
    "power": '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><path d="M12 2v10"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
    "save": '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8"/><path d="M7 3v5h8"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="M8 12l3 3 5-6"/>',
    "alert": '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "x": '<path d="M18 6L6 18M6 6l12 12"/>',
    "minus": '<path d="M5 12h14"/>',
    "maximize": '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "minimize": '<path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "activity": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "flask": '<path d="M9 2h6"/><path d="M10 2v6l-5.5 9.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-3.5L14 8V2"/><path d="M7.5 15h9"/>',
    "terminal": '<path d="M4 17l6-6-6-6"/><path d="M12 19h8"/>',
    "file-text": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8"/>',
    "sliders": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "bookmark": '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    "brain": '<path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/>',
    "palette": '<circle cx="12" cy="12" r="10"/><circle cx="7.5" cy="10.5" r="1.3"/><circle cx="12" cy="7" r="1.3"/><circle cx="16.5" cy="10.5" r="1.3"/><path d="M12 22a2.5 2.5 0 0 1 0-5h1.5a3 3 0 0 0 3-3"/>',
    "columns": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18"/>',
    "thinking": '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 21l1.9-5.4A8 8 0 1 1 21 12z"/><path d="M8.5 12h.01M12 12h.01M15.5 12h.01"/>',
    "sidebar-left": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    "sidebar-right": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "dot": '<circle cx="12" cy="12" r="6" fill="currentColor" stroke="none"/>',
    "dot-open": '<circle cx="12" cy="12" r="5.5"/>',
}

ROLE_KEYS = {"fg": "fg", "accent": "accent", "dim": "dim", "danger": "danger", "warn": "warn"}
_theme = {"fg": "#39ff14", "accent": "#39ff14", "dim": "#1fae3c", "danger": "#ff4d4d", "warn": "#ffd23f"}
_items = {}      # id(widget) -> (widget, name, role, size, kind, extra)
_style = {"bevel": False, "light_ui": False}


def svg(name: str, color: str, stroke: float = 1.8, top: str = None, opacity: float = 1.0) -> str:
    """`top` makes the stroke a vertical gradient (top colour -> `color`), used for the bevel look."""
    paint = "url(#g)" if top else color
    defs = (f'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="2" x2="0" y2="22">'
            f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{color}"/></linearGradient></defs>'
            if top else "")
    body = PATHS[name].replace("currentColor", paint)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{paint}" '
            f'stroke-opacity="{opacity}" fill-opacity="{opacity}" stroke-width="{stroke}" stroke-linecap="round" '
            f'stroke-linejoin="round">{defs}{body}</svg>')


def _render(markup: str, px: int, dx: float = 0, dy: float = 0) -> QImage:
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(dx, dy)
    QSvgRenderer(QByteArray(markup.encode())).render(p)
    p.end()
    return img


def pixmap(name: str, color: str, size: int = 16) -> QPixmap:
    app = QGuiApplication.instance()
    dpr = max(2.0, app.devicePixelRatio() if app else 2.0)
    px = int(size * dpr)
    if not _style["bevel"]:
        img = _render(svg(name, color), px)
    else:
        # Bevel / emboss: soft shadow below, bright edge above, and a top-lit gradient stroke on top.
        top = QColor(color).lighter(165).name() if not _style["light_ui"] else QColor(color).lighter(140).name()
        img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.drawImage(0, 0, _render(svg(name, "#000000", 2.1, opacity=0.38 if not _style["light_ui"] else 0.22),
                                  px, 0, 0.9 * dpr))
        p.drawImage(0, 0, _render(svg(name, "#ffffff", 1.9, opacity=0.30 if not _style["light_ui"] else 0.85),
                                  px, 0, -0.55 * dpr))
        p.drawImage(0, 0, _render(svg(name, color, 1.9, top=top), px))
        p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str, size: int = 16) -> QIcon:
    ic = QIcon(pixmap(name, color, size))
    ic.addPixmap(pixmap(name, _theme["dim"], size), QIcon.Mode.Disabled)
    return ic


def write_png(name: str, color_: str, size: int, path: str) -> str:
    """Save an icon as a PNG (for style sheets, which need an image file)."""
    pixmap(name, color_, size).save(path)
    return path


def color(role: str) -> str:
    return _theme.get(ROLE_KEYS.get(role, "fg"), _theme["fg"])


def _apply(widget, name, role, size, kind, extra):
    try:
        if kind == "tab":
            widget.setTabIcon(extra, icon(name, color(role), size))
            widget.setIconSize(QSize(size, size))
        elif isinstance(widget, QAbstractButton):
            widget.setIcon(icon(name, color(role), size))
            widget.setIconSize(QSize(size, size))
        elif isinstance(widget, QLabel):
            widget.setPixmap(pixmap(name, color(role), size))
            widget.setFixedSize(size + 2, size + 2)
        return True
    except RuntimeError:          # widget was deleted
        return False


def set(widget, name: str, role: str = "fg", size: int = 16):
    _items[id(widget)] = (widget, name, role, size, "widget", None)
    _apply(widget, name, role, size, "widget", None)
    widget.destroyed.connect(lambda *_, k=id(widget): _items.pop(k, None))


def tab(tabs: QTabWidget, index: int, name: str, role: str = "dim", size: int = 15):
    key = (id(tabs), index)
    _items[key] = (tabs, name, role, size, "tab", index)
    _apply(tabs, name, role, size, "tab", index)


def clear_tabs(tabs):
    """Forget icon registrations for a tab widget (its tab order changed)."""
    for key in [k for k in _items if isinstance(k, tuple) and k[0] == id(tabs)]:
        _items.pop(key, None)


def recolor(theme: dict):
    _theme.update(fg=theme["fg"], accent=theme["accent"], dim=theme["dim"], danger=theme["danger"],
                  warn=theme.get("warn", "#e0a800"))
    _style.update(bevel=bool(theme.get("glass")), light_ui=bool(theme.get("light")))
    for key, (w, name, role, size, kind, extra) in list(_items.items()):
        if not _apply(w, name, role, size, kind, extra):
            _items.pop(key, None)


STATE_ICON = {"ready": ("dot", "accent"), "starting": ("dot", "warn"), "stopping": ("dot", "warn"),
              "crashed": ("dot", "danger"), "idle": ("dot-open", "dim")}


def set_state(label: QLabel, state: str, size: int = 12):
    name, role = STATE_ICON.get(state, ("dot-open", "dim"))
    set(label, name, role, size)
