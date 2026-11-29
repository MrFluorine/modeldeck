"""Cross-platform smoke test for CI (no model needed). Exits non-zero if any check fails.

Usage: QT_QPA_PLATFORM=offscreen python tests/ci_smoke.py OUT_DIR
Saves a screenshot per theme to OUT_DIR.
"""
import os
import platform
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MODELDECK_HOME", tempfile.mkdtemp(prefix="modeldeck-ci-"))
OUT = sys.argv[1] if len(sys.argv) > 1 else "ci-shots"
os.makedirs(OUT, exist_ok=True)

results = []


def check(name, fn):
    try:
        detail = fn()
        ok = detail is not False
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail if detail not in (None, True, False) else ''}", flush=True)
    except Exception:
        results.append(False)
        print(f"FAIL  {name}\n{traceback.format_exc()}", flush=True)


from PySide6.QtCore import QEventLoop, QTimer, QUrl   # noqa: E402
from PySide6.QtGui import QGuiApplication   # noqa: E402
from PySide6.QtWidgets import QApplication   # noqa: E402

app = QApplication(sys.argv[:1])
print(f"Python {sys.version.split()[0]} on {platform.system()} {platform.release()} ({platform.machine()})", flush=True)


def pump(sec=0.3):
    loop = QEventLoop()
    QTimer.singleShot(int(sec * 1000), loop.quit)
    loop.exec()


from modeldeck import context, store   # noqa: E402
from modeldeck.backends import BACKENDS, make_backend   # noqa: E402
from modeldeck.recorder import Recorder   # noqa: E402
from modeldeck.sysstats import snapshot   # noqa: E402
from modeldeck.ui.chat import MessageWidget, to_html   # noqa: E402
from modeldeck.ui.window import MainWindow   # noqa: E402

w = MainWindow()
w.resize(1280, 820)
w.show()
pump(1.5)

check("window opens with all tabs", lambda: w.center.count() == 4 and w.left_tabs.count() == 2 and w.right_tabs.count() == 5
      or False)


def themes():
    for key in ("hacker", "midnight", "light"):
        w.look_panel.theme.setCurrentIndex(w.look_panel.theme.findData(key))
        pump(0.6)
        w.grab().save(os.path.join(OUT, f"{platform.system().lower()}_{key}.png"))
    return "hacker, midnight, light"


check("theme switching + screenshots", themes)


def panels_and_docking():
    w.toggle_left()
    pump()
    assert not w.left_tabs.isVisible()
    w.toggle_left()
    w.toggle_right()
    pump()
    assert not w.right_tabs.isVisible()
    w._tab_drag_started()
    pump()
    assert w.drop_zone.isVisible()
    w._dock_page(w.sys_panel)
    pump(0.5)
    assert w.right_dock.count() == 1
    w.grab().save(os.path.join(OUT, f"{platform.system().lower()}_docked.png"))
    w.toggle_right()
    pump()
    titles = [w.center.widget(i).property("tabTitle") for i in range(w.center.count())]
    assert titles == ["Chat", "System", "Evals", "Server log"], titles
    return "collapse, dock, auto-return"


check("collapsible panels + docking", panels_and_docking)


def code_render():
    md = "Here:\n\n```html\n<!DOCTYPE html>\n<p>hi</p>\n```\n\n```python\nprint(1)\n```"
    page, codes = to_html(md)
    assert len(codes) == 2 and page.count("preview:") == 1, (len(codes), page.count("preview:"))
    w.conv["messages"] = [{"role": "user", "content": "show code"}, {"role": "assistant", "content": md}]
    w._render_conversation()
    pump()
    msg = [m for m in w.chat.container.findChildren(MessageWidget) if m.role == "assistant"][0]
    msg.body._link(QUrl("copy:1"))
    assert QGuiApplication.clipboard().text() == "print(1)"
    mime = msg.body.createMimeDataFromSelection()
    assert "text/markdown" not in mime.formats()
    return "panels, copy, clean clipboard"


check("code blocks render and copy", code_render)


def backends():
    out = []
    for key in BACKENDS:
        ok, msg = make_backend(key, {}).detect()
        out.append(f"{key}={'yes' if ok else 'no'}")
    return ", ".join(out)


check("backend detection runs on this OS", backends)
check("llama.cpp command builds", lambda: make_backend("llamacpp", {"ctx": 4096, "gpu_layers": 0}).command(
    os.path.join("models", "x.gguf"), 5555)[1][:2] == ["-m", os.path.join("models", "x.gguf")] or False)


def memory_and_history():
    store.add_memory("CI fact")
    assert any(f["text"] == "CI fact" for f in store.load_memory())
    c = store.new_conversation()
    c["messages"] = [{"role": "user", "content": "hi"}]
    store.save_conversation(c)
    assert store.load_conversation(c["id"])["messages"][0]["content"] == "hi"
    sysmsg = context.system_with_memory("Be nice.", store.load_memory(), True)
    assert "CI fact" in sysmsg
    return f"data folder {store.data_dir()}"


check("memory + chat history storage", memory_and_history)


def system_monitor():
    w.center.setCurrentWidget(w.sys_panel)
    pump(2.5)
    s = snapshot()
    gpu = w.sys_panel.c_gpu.value.text()
    return f"RAM {s['ram_used_gb']:.1f}/{s['ram_total_gb']:.0f} GB, cores {len(w.sys_panel.cores.values)}, GPU {gpu}"


check("system monitor samples", system_monitor)
check("microphone support loads", lambda: f"available={Recorder.available()[0]} ({Recorder.available()[1] or 'ok'})")


def shutdown():
    t0 = time.time()
    w.close()
    pump(0.5)
    return f"closed in {time.time() - t0:.1f}s"


check("clean shutdown", shutdown)
print(f"\n{sum(results)}/{len(results)} checks passed", flush=True)
sys.exit(0 if all(results) else 1)
