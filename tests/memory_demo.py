"""Live check of persona, memory and context trimming in the real window (off-screen).

Usage: MODELDECK_HOME=/tmp/md-mem QT_QPA_PLATFORM=offscreen python tests/memory_demo.py OUT_DIR --python ~/lfm3/bin/python
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QEventLoop, QTimer   # noqa: E402
from PySide6.QtWidgets import QApplication   # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--python", default="")
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)

from modeldeck import store   # noqa: E402
from modeldeck.ui.panels import PROMPT_TEMPLATES   # noqa: E402

s = store.load_settings()
s["backend_options"]["mlx"]["python"] = args.python
s.update(theme="hacker", model="LiquidAI/LFM3-Omni-2B-MLX-4bit", backend="mlx", geometry=None,
         system_prompt=PROMPT_TEMPLATES["Hani (cheerful buddy)"], memory_enabled=True)
s["params"].update(max_tokens=150, temperature=0.2)
store.save_settings(s)
store.save_memory([])

app = QApplication(sys.argv[:1])
from modeldeck.ui.window import MainWindow   # noqa: E402

results = []


def wait(cond, timeout):
    loop, t0 = QEventLoop(), time.time()
    t = QTimer(interval=100)
    t.timeout.connect(lambda: (cond() or time.time() - t0 > timeout) and loop.quit())
    t.start()
    loop.exec()
    t.stop()
    return cond()


def say(win, text):
    win.input.edit.setPlainText(text)
    win.input._submit()
    wait(lambda: win.worker is None, 180)
    msgs = win.conv["messages"]
    return (msgs[-1].get("content", "") if msgs and msgs[-1]["role"] == "assistant" else ""), \
        (msgs[-1].get("stats", {}) if msgs else {})


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}", flush=True)


win = MainWindow()
win.show()
wait(lambda: win.model_panel.model.count() > 0, 60)
win.model_panel._load()
wait(lambda: win.server.state in ("ready", "crashed"), 300)
check("model ready", win.server.state == "ready")

# 1) persona
reply, _ = say(win, "Hi! Who are you, in one short line?")
check("Hani persona", "hani" in reply.lower(), repr(reply[:120]))

# 2) memory via chat command, recalled in a brand-new chat
win.input.edit.setPlainText("/remember My favourite colour is teal and I live in Pune.")
win.input._submit()
check("/remember saved", any("teal" in f["text"] for f in store.load_memory()), str(store.load_memory()))
win._new_chat()
reply, _ = say(win, "Quick quiz: what's my favourite colour and which city do I live in?")
check("memory recalled in a new chat", "teal" in reply.lower() and "pune" in reply.lower(), repr(reply[:160]))
win.grab().save(os.path.join(args.out, "memory_recall.png"))

# 3) consistency inside a chat + trimming with a tiny budget
win._new_chat()
reply, _ = say(win, "Remember this code word for later in this chat: PINEAPPLE-42. Just say OK.")
reply, _ = say(win, "What was the code word I gave you?")
check("recalls earlier message in the same chat", "pineapple" in reply.lower(), repr(reply[:100]))
win.s["context_tokens"] = 1100
for i in range(4):
    say(win, f"Tell me a 3-sentence fact about planet number {i + 3}. " + "Please be detailed. " * 15)
reply, stats = say(win, "In one word, what is 2+2?")
check("long chat trimmed instead of failing", stats.get("context_dropped", 0) > 0 and reply.strip() != "",
      f"dropped={stats.get('context_dropped')} prompt_tokens={stats.get('prompt_tokens')} reply={reply.strip()[:40]!r}")
check("prompt stayed within budget", (stats.get("prompt_tokens") or 0) <= 1100,
      f"prompt_tokens={stats.get('prompt_tokens')}")
print("learned tokens/char:", win.s.get("token_ratio"))
win.grab().save(os.path.join(args.out, "trimmed.png"))

win.input.edit.setPlainText("/forget teal")
win.input._submit()
check("/forget removed it", not any("teal" in f["text"] for f in store.load_memory()))
win.close()
print(f"\n{sum(results)}/{len(results)} checks passed; server after close: {win.server.state}")
