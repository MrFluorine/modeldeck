"""Drive the real window: load a model, chat with an image, open System, switch themes; save screenshots.

Usage: MODELDECK_HOME=/tmp/md-test QT_QPA_PLATFORM=offscreen python tests/gui_demo.py OUT_DIR --python ~/lfm3/bin/python
Screenshots of the transparent theme are composited onto a busy background to show the see-through effect.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QEventLoop, QPointF, QTimer   # noqa: E402
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap   # noqa: E402
from PySide6.QtWidgets import QApplication   # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--python", default="")
ap.add_argument("--model", default="LiquidAI/LFM3-Omni-2B-MLX-4bit")
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)

from modeldeck import store   # noqa: E402

s = store.load_settings()
s["backend_options"]["mlx"]["python"] = args.python
s.update(theme="hacker", model=args.model, backend="mlx", geometry=None)
s["params"]["max_tokens"] = 120
s["params"]["temperature"] = 0.2
store.save_settings(s)

app = QApplication(sys.argv[:1])
from modeldeck.ui.window import MainWindow   # noqa: E402

ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "assets", "sign.png")


def wait(cond, timeout):
    loop, t0 = QEventLoop(), time.time()
    t = QTimer(interval=100)
    t.timeout.connect(lambda: (cond() or time.time() - t0 > timeout) and loop.quit())
    t.start()
    loop.exec()
    t.stop()
    return cond()


def pause(sec):
    wait(lambda: False, sec)


def shot(win, name, see_through=False):
    img = win.grab()
    if see_through:     # paint a "desktop" behind the window to show transparency
        bg = QPixmap(img.size())
        p = QPainter(bg)
        g = QLinearGradient(QPointF(0, 0), QPointF(img.width(), img.height()))
        g.setColorAt(0, QColor("#4b2a7a"))
        g.setColorAt(0.5, QColor("#c2504a"))
        g.setColorAt(1, QColor("#f0b44c"))
        p.fillRect(bg.rect(), g)
        p.setPen(QColor(255, 255, 255, 150))
        p.setFont(QFont("Helvetica", 46, QFont.Weight.Bold))
        for i in range(0, img.height(), 120):
            p.drawText(30, i + 80, "desktop wallpaper behind the window  ✦  ")
        p.drawPixmap(0, 0, img)
        p.end()
        img = bg
    path = os.path.join(args.out, name)
    img.save(path)
    print("saved", path, flush=True)


win = MainWindow()
win.resize(1440, 900)
win.show()
pause(2)
wait(lambda: win.model_panel.model.count() > 0, 60)
shot(win, "1_start_hacker.png", see_through=True)

win.model_panel._load()
ok = wait(lambda: win.server.state in ("ready", "crashed"), 300)
print("server:", win.server.state, flush=True)
win.input.add_attachment("image", ASSET)
win.input.edit.setPlainText("What does this sign say? Then give me one fun fact about night shops, in one line.")
win.input._submit()
wait(lambda: win.worker is None, 120)
pause(1)
shot(win, "2_chat_hacker.png", see_through=True)

win.input.edit.setPlainText("Write a haiku about a terminal that never sleeps.")
win.input._submit()
pause(1.2)
win.center.setCurrentWidget(win.sys_panel)
pause(2.5)
shot(win, "3_system_while_generating.png", see_through=True)
wait(lambda: win.worker is None, 120)
pause(3)
win.center.setCurrentIndex(0)

win.look_panel.theme.setCurrentIndex(win.look_panel.theme.findData("midnight"))
pause(1.5)
shot(win, "4_chat_midnight.png", see_through=True)
win.center.setCurrentWidget(win.sys_panel)
pause(2)
shot(win, "5_system_midnight.png", see_through=True)
win.center.setCurrentIndex(0)
win.look_panel.theme.setCurrentIndex(win.look_panel.theme.findData("light"))
pause(1.5)
shot(win, "6_chat_light.png", see_through=True)
print("last stats:", win.st_speed.text(), "|", win.st_mem.text(), flush=True)
win.close()
print("server after close:", win.server.state, win.server.pid(), flush=True)
