"""Entry point: python -m modeldeck  [--screenshot out.png] [--theme hacker|midnight|light]"""
import argparse
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from . import __version__


def main():
    ap = argparse.ArgumentParser(prog="modeldeck", description="Load and chat with local models.")
    ap.add_argument("--screenshot", help="save a screenshot of the window to this file after start-up, then quit")
    ap.add_argument("--theme", help="override the theme for this run")
    ap.add_argument("--version", action="version", version=f"ModelDeck {__version__}")
    args, qt_args = ap.parse_known_args()

    QApplication.setApplicationName("ModelDeck")
    QApplication.setOrganizationName("ModelDeck")
    app = QApplication([sys.argv[0]] + qt_args)
    from .ui.window import MainWindow
    win = MainWindow()
    if args.theme:
        win.s["theme"] = args.theme
        win._apply_theme(initial=True)
    win.show()
    if args.screenshot:
        def shot():
            win.grab().save(args.screenshot)
            win.close()
            app.quit()
        QTimer.singleShot(2500, shot)
    sys.exit(app.exec())
