"""End-to-end smoke test without the GUI: start a model server through ServerManager, stream chats, stop it.

Usage: python tests/smoke_backend.py mlx LiquidAI/LFM3-Omni-2B-MLX-4bit --python ~/lfm3/bin/python
       python tests/smoke_backend.py llamacpp /path/to/model.gguf
"""
import argparse
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer   # noqa: E402

from modeldeck.backends import make_backend   # noqa: E402
from modeldeck.client import ChatWorker, content_parts   # noqa: E402
from modeldeck.server import ServerManager   # noqa: E402

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "assets")
app = QCoreApplication(sys.argv[:1])
results = []


def wait_for(cond, timeout_s):
    loop, t0 = QEventLoop(), time.time()
    timer = QTimer(interval=200)
    timer.timeout.connect(lambda: (cond() or time.time() - t0 > timeout_s) and loop.quit())
    timer.start()
    loop.exec()
    timer.stop()
    return cond()


def check(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


def chat(mgr, backend, text, attachments=(), max_tokens=80, cancel_after=None):
    body = {"model": mgr.api_model, "stream": True, "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": content_parts(text, list(attachments))}]}
    body.update(backend.map_params({"temperature": 0, "top_p": 1, "max_tokens": max_tokens}))
    out = {"text": "", "stats": None, "err": None}
    w = ChatWorker(mgr.base_url, body)
    w.delta.connect(lambda k, t: out.__setitem__("text", out["text"] + (t if k == "content" else "")))
    w.done.connect(lambda s: out.__setitem__("stats", s))
    w.failed.connect(lambda e: out.__setitem__("err", e))
    w.start()
    if cancel_after:
        QTimer.singleShot(int(cancel_after * 1000), w.cancel)
    wait_for(lambda: w.isFinished(), 300)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("backend")
    ap.add_argument("model")
    ap.add_argument("--python", default="")
    args = ap.parse_args()
    opts = {"python": args.python, "server": "mlx_vlm"} if args.backend == "mlx" else {"ctx": 4096, "gpu_layers": 99}
    backend = make_backend(args.backend, opts)
    ok, msg = backend.detect()
    check("detect", ok, msg)
    mgr = ServerManager()
    states = []
    mgr.stateChanged.connect(lambda s, m: states.append((s, m.splitlines()[0] if m else "")))

    t0 = time.time()
    mgr.start(backend, args.model)
    check("server ready", wait_for(lambda: mgr.state in ("ready", "crashed"), 600) and mgr.state == "ready",
          f"{time.time() - t0:.1f}s at {mgr.base_url}  pid={mgr.pid()}")
    if mgr.state != "ready":
        print("\n".join(mgr.tail[-15:]))
        return

    r = chat(mgr, backend, "Reply with exactly: ModelDeck works.")
    check("text chat (streaming)", not r["err"] and "modeldeck" in r["text"].lower(),
          f"{r['text'].strip()!r}  {r['stats'] and r['stats'].get('tok_s')} tok/s  err={r['err']}")

    r = chat(mgr, backend, "What text is on this sign?", [{"kind": "image", "path": os.path.join(ASSETS, "sign.png"),
                                                           "name": "sign.png"}], 40)
    check("image input", not r["err"] and "24" in r["text"], f"{r['text'].strip()[:80]!r} err={r['err']}")

    if args.backend == "mlx":
        body_audio = [{"kind": "audio", "path": os.path.join(ASSETS, "speech.wav"), "name": "speech.wav"}]
        r = chat(mgr, backend, "Transcribe this audio.", body_audio, 40)
        check("audio input", not r["err"] and "mumbai" in r["text"].lower(), f"{r['text'].strip()[:80]!r} err={r['err']}")

    r = chat(mgr, backend, "Write a 500-word essay about the ocean.", max_tokens=600, cancel_after=1.5)
    s = r["stats"] or {}
    check("stop mid-answer", s.get("cancelled") and (s.get("completion_tokens") or 0) < 500,
          f"{s.get('completion_tokens')} tokens before stop")

    r = chat(mgr, backend, "Say hi.", max_tokens=10)
    check("server still fine after stop", not r["err"] and r["text"].strip() != "", repr(r["text"].strip()))

    port = int(mgr.base_url.rsplit(":", 1)[1])
    mgr.stop()
    wait_for(lambda: mgr.state == "idle", 15)
    s = socket.socket()
    freed = s.connect_ex(("127.0.0.1", port)) != 0
    s.close()
    check("unload frees the port", mgr.state == "idle" and freed, f"state={mgr.state}")

    mgr2 = ServerManager()
    mgr2.start(backend, "does-not-exist/definitely-not-a-model" if args.backend == "mlx" else "/nonexistent.gguf")
    wait_for(lambda: mgr2.state in ("ready", "crashed"), 120)
    check("bad model -> clear 'crashed' state, app unaffected", mgr2.state == "crashed",
          (mgr2.tail[-1][:100] if mgr2.tail else ""))
    mgr2.shutdown()
    print(f"\n{sum(results)}/{len(results)} checks passed; states seen: {[s for s, _ in states]}")


main()
