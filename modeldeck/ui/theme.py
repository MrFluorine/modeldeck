"""Themes. 'hacker' is a frameless, see-through window with green monospace text."""

THEMES = {
    "hacker": dict(
        name="Hacker (transparent)", frameless=True, translucent=True,
        bg=(2, 10, 4), panel=(0, 24, 8), input=(0, 18, 6), fg="#39ff14", dim="#1fae3c", accent="#39ff14",
        border="#1d6b2b", user="#b6ffc4", danger="#ff4d4d", warn="#ffd23f", selection="#0f5c1d",
        fonts=["JetBrains Mono", "Menlo", "Consolas", "DejaVu Sans Mono", "Courier New", "monospace"]),
    "midnight": dict(
        name="Midnight Glass", frameless=False, translucent=True, glass=True, light=False,
        bg=(14, 18, 32), bg2=(38, 24, 58), panel=(24, 27, 36), input=(30, 33, 44), fg="#e9ebf5", dim="#9198b3",
        accent="#7aa2f7",
        border="#2f3447", user="#c0caf5", danger="#f7768e", warn="#e0af68", selection="#33467c",
        fonts=["Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Ubuntu", "Arial"]),
    "light": dict(
        name="Light Glass", frameless=False, translucent=True, glass=True, light=True,
        bg=(232, 238, 250), bg2=(250, 236, 244), panel=(241, 242, 245), input=(255, 255, 255), fg="#1d1d1f",
        dim="#5f6168",
        accent="#0a66c2", border="#d2d2d7", user="#0a3d62", danger="#c62828", warn="#b26a00", selection="#cfe3ff",
        fonts=["Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Ubuntu", "Arial"]),
}


def rgba(rgb, alpha):
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {int(alpha * 255)})"


def _rgb(hexcolor):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def glass_rules(t: dict, a: float, font_size: int) -> str:
    """Frosted glass surfaces with bevelled edges: light top edge, dark bottom edge; pressed buttons invert."""
    light = t.get("light")
    acc = _rgb(t["accent"])
    W = lambda x: f"rgba(255, 255, 255, {int(x * 255)})"     # noqa: E731
    K = lambda x: f"rgba(0, 0, 0, {int(x * 255)})"           # noqa: E731
    A = lambda x: f"rgba({acc[0]}, {acc[1]}, {acc[2]}, {int(x * 255)})"   # noqa: E731
    edge, hi, lo = (K(0.10), W(0.95), K(0.16)) if light else (W(0.10), W(0.26), K(0.45))
    surf, surf_hi = (W(0.52), W(0.80)) if light else (W(0.055), W(0.11))
    btn_top, btn_bot = (W(0.95), W(0.62)) if light else (W(0.17), W(0.045))
    btn_top_h, btn_bot_h = (W(1.0), W(0.75)) if light else (W(0.24), W(0.08))
    inset = W(0.72) if light else K(0.28)
    bg2 = t.get("bg2", t["bg"])
    return f"""
    #root {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {rgba(t['bg'], a)}, stop:1 {rgba(bg2, a)});
             border: 1px solid {edge}; border-radius: 12px; }}
    QWidget#titleBar {{ border-bottom: 1px solid {edge}; }}
    QWidget#statusBar {{ border-top: 1px solid {edge}; }}
    QSplitter::handle {{ background: transparent; }}
    QTabWidget::pane {{ background: {surf}; border: 1px solid {edge}; border-top-color: {hi}; border-bottom-color: {lo};
                        border-radius: 12px; }}
    QTabBar::tab {{ color: {t['dim']}; padding: 5px 12px; margin: 3px 2px; border-radius: 8px;
                    border: 1px solid transparent; }}
    QTabBar::tab:selected {{ color: {t['fg']}; background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {btn_top},
                    stop:1 {btn_bot}); border: 1px solid {edge}; border-top-color: {hi}; border-bottom-color: {lo}; }}
    QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {btn_top}, stop:1 {btn_bot});
                   border: 1px solid {edge}; border-top-color: {hi}; border-bottom-color: {lo}; border-radius: 9px;
                   padding: 6px 12px; color: {t['fg']}; }}
    QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {btn_top_h}, stop:1 {btn_bot_h});
                         color: {t['fg']}; border-color: {edge}; border-top-color: {hi}; border-bottom-color: {lo}; }}
    QPushButton:pressed {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {btn_bot}, stop:1 {btn_top});
                           border-top-color: {lo}; border-bottom-color: {hi}; padding-top: 7px; padding-bottom: 5px; }}
    QPushButton:disabled {{ color: {t['dim']}; background: {surf}; }}
    QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {A(0.42 if not light else 0.30)},
                           stop:1 {A(0.16 if not light else 0.12)}); border: 1px solid {A(0.55)};
                           border-top-color: {hi}; color: {t['fg']}; font-weight: bold; }}
    QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {A(0.55 if not light else 0.40)},
                                 stop:1 {A(0.22 if not light else 0.16)}); }}
    QPushButton#danger {{ color: {t['danger']}; }}
    QPushButton#winBtn, QPushButton#winClose, QPushButton#chip {{ background: transparent; border: none; padding: 2px 8px; }}
    QPushButton#chip {{ border: 1px solid {edge}; border-radius: 10px; background: {surf}; }}
    QPlainTextEdit, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget {{ background: {inset};
        border: 1px solid {edge}; border-top-color: {lo}; border-bottom-color: {hi}; border-radius: 9px; padding: 5px; }}
    QFrame#msgUser, QWidget#statCard {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {surf_hi},
        stop:1 {surf}); border: 1px solid {edge}; border-top-color: {hi}; border-bottom-color: {lo}; border-radius: 12px; }}
    QFrame#msgModel {{ background: {surf}; border: 1px solid {edge}; border-left: 3px solid {t['accent']};
                       border-radius: 10px; }}
    QLabel#console {{ background: {inset}; border: 1px solid {edge}; border-top-color: {lo}; border-bottom-color: {hi};
                      border-radius: 10px; }}
    QGroupBox {{ background: {surf}; border: 1px solid {edge}; border-top-color: {hi}; border-radius: 10px; }}
    QScrollBar::handle:vertical {{ background: {K(0.25) if light else W(0.18)}; }}
    """


def checkbox_rules(t: dict, tick_path: str) -> str:
    on_bg = t["accent"]
    return f"""
    QCheckBox {{ spacing: 7px; }}
    QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {t['border'] if not t.get('glass') else t['dim']};
                            border-radius: 4px; background: transparent; }}
    QCheckBox::indicator:hover {{ border-color: {t['accent']}; }}
    QCheckBox::indicator:checked {{ background: {on_bg}; border-color: {on_bg}; image: url("{tick_path}"); }}
    """


def stylesheet(key: str, opacity: float, font_size: int, translucent_ok: bool = True, tick_path: str = "") -> str:
    t = THEMES[key]
    a = opacity if (t["translucent"] and translucent_ok) else 1.0
    if t.get("glass") and t.get("light"):
        a = max(a, 0.72)              # keep dark text readable over a bright, see-through window
    panel_a = min(1.0, a + 0.06) if t["translucent"] else 1.0
    fam = ", ".join(f'"{f}"' for f in t["fonts"])
    return f"""
    * {{ font-family: {fam}; font-size: {font_size}px; color: {t['fg']}; }}
    #root {{ background: {rgba(t['bg'], a)}; border: 1px solid {t['border'] if t['translucent'] else 'transparent'};
             border-radius: {10 if t['translucent'] else 0}px; }}
    QWidget#titleBar {{ background: transparent; border-bottom: 1px solid {t['border']}; }}
    QLabel#title {{ color: {t['accent']}; font-weight: bold; letter-spacing: 2px; }}
    QLabel#dim, QLabel#msgFooter, QLabel#hint {{ color: {t['dim']}; }}
    QLabel#msgHeaderUser {{ color: {t['user']}; font-weight: bold; }}
    QLabel#msgHeaderModel {{ color: {t['accent']}; font-weight: bold; }}
    QLabel#error {{ color: {t['danger']}; }}
    QSplitter::handle {{ background: {t['border']}; }}
    QSplitter::handle:horizontal {{ width: 1px; }}
    QTabWidget::pane {{ border: 1px solid {t['border']}; background: {rgba(t['panel'], panel_a)}; border-radius: 6px; }}
    QTabBar::tab {{ background: transparent; color: {t['dim']}; padding: 6px 12px; border: none; }}
    QTabBar::tab:selected {{ color: {t['accent']}; border-bottom: 2px solid {t['accent']}; }}
    QScrollArea, QScrollArea > QWidget > QWidget#chatContainer {{ background: transparent; border: none; }}
    QTextBrowser#msgBody {{ background: transparent; border: none; selection-background-color: {t['selection']}; }}
    QFrame#msgUser {{ background: {rgba(t['input'], panel_a)}; border: 1px solid {t['border']}; border-radius: 8px; }}
    QFrame#msgModel {{ background: transparent; border: none; border-left: 2px solid {t['accent']}; }}
    QPlainTextEdit, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget {{
        background: {rgba(t['input'], panel_a)}; border: 1px solid {t['border']}; border-radius: 6px; padding: 4px;
        selection-background-color: {t['selection']}; }}
    QPlainTextEdit#console {{ font-family: "JetBrains Mono", "Menlo", "Consolas", "DejaVu Sans Mono", monospace;
        font-size: {max(10, font_size - 2)}px; }}
    QComboBox QAbstractItemView {{ background: {rgba(t['panel'], 1)}; border: 1px solid {t['border']};
        selection-background-color: {t['selection']}; }}
    QListWidget::item {{ padding: 6px; border-radius: 4px; }}
    QListWidget::item:selected {{ background: {t['selection']}; }}
    QPushButton {{ background: transparent; border: 1px solid {t['border']}; border-radius: 6px; padding: 5px 10px; }}
    QPushButton:hover {{ border-color: {t['accent']}; color: {t['accent']}; }}
    QPushButton:disabled {{ color: {t['dim']}; border-color: {t['border']}; }}
    QPushButton#primary {{ border-color: {t['accent']}; color: {t['accent']}; font-weight: bold; }}
    QPushButton#danger {{ border-color: {t['danger']}; color: {t['danger']}; }}
    QPushButton#winBtn, QPushButton#winClose {{ border: none; padding: 2px 8px; color: {t['dim']}; }}
    QPushButton#winBtn:hover {{ color: {t['accent']}; }}
    QPushButton#winClose:hover {{ color: {t['danger']}; }}
    QPushButton#chip {{ border-radius: 10px; padding: 2px 8px; color: {t['dim']}; }}
    QCheckBox, QRadioButton {{ background: transparent; }}
    QGroupBox {{ border: 1px solid {t['border']}; border-radius: 6px; margin-top: 14px; padding-top: 6px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {t['dim']}; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t['border']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 12px; margin: -5px 0; border-radius: 6px; background: {t['accent']}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; }}
    QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QStatusBar, QWidget#statusBar {{ background: transparent; border-top: 1px solid {t['border']}; }}
    QWidget#statCard {{ background: {rgba(t['input'], panel_a)}; border: 1px solid {t['border']}; border-radius: 8px; }}
    QLabel#bigValue {{ color: {t['accent']}; font-size: {font_size + 9}px; font-weight: bold; }}
    QLabel#console {{ font-family: "JetBrains Mono", "Menlo", "Consolas", "DejaVu Sans Mono", monospace;
        font-size: {max(10, font_size - 1)}px; background: {rgba(t['input'], panel_a)}; border: 1px solid {t['border']};
        border-radius: 6px; padding: 8px; }}
    QFrame#dropZone {{ border: 2px dashed {t['border']}; border-radius: 12px; background: {rgba(t['panel'], panel_a)}; }}
    QFrame#dropZone[active="true"] {{ border-color: {t['accent']}; background: {rgba(t['input'], min(1.0, panel_a + 0.1))}; }}
    QPushButton#toggle {{ border: none; background: transparent; padding: 1px 4px; }}
    QProgressBar#level {{ border: none; background: {t['border']}; border-radius: 2px; }}
    QProgressBar#level::chunk {{ background: {t['accent']}; border-radius: 2px; }}
    QToolTip {{ background: {rgba(t['panel'], 1)}; border: 1px solid {t['border']}; padding: 4px; }}
    """ + (glass_rules(t, a, font_size) if t.get("glass") else "") + (checkbox_rules(t, tick_path) if tick_path else "")
