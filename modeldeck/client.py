"""Streaming chat requests to any OpenAI-compatible server, run off the UI thread."""
import base64
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request

from PySide6.QtCore import QThread, Signal

AUDIO_FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "m4a", ".ogg": "ogg"}


def content_parts(text: str, attachments: list):
    """Build OpenAI-style message content: images as image_url, audio as input_audio, then the text."""
    if not attachments:
        return text
    parts = []
    for a in attachments:
        try:
            data = base64.b64encode(open(a["path"], "rb").read()).decode()
        except OSError:
            continue
        if a["kind"] == "image":
            mime = mimetypes.guess_type(a["path"])[0] or "image/png"
            parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})
        else:
            fmt = AUDIO_FORMATS.get(os.path.splitext(a["path"])[1].lower(), "wav")
            parts.append({"type": "input_audio", "input_audio": {"data": data, "format": fmt}})
    if text:
        parts.append({"type": "text", "text": text})
    return parts


class ChatWorker(QThread):
    delta = Signal(str, str)      # kind ("content" | "reasoning"), text
    done = Signal(dict)           # stats
    failed = Signal(str)

    def __init__(self, base_url: str, body: dict, parent=None):
        super().__init__(parent)
        self.url = base_url.rstrip("/") + "/v1/chat/completions"
        self.body = body
        self._cancel = False
        self._resp = None

    def cancel(self):
        self._cancel = True
        try:
            if self._resp is not None:
                self._resp.close()
        except Exception:
            pass

    def run(self):
        req = urllib.request.Request(self.url, json.dumps(self.body).encode(), {"Content-Type": "application/json"})
        t0, ttft, chunks, usage, timings, finish = time.perf_counter(), None, 0, None, None, None
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                self._resp = r
                for raw in r:
                    if self._cancel:
                        break
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        c = json.loads(payload)
                    except ValueError:
                        continue
                    if c.get("error"):
                        raise RuntimeError(str(c["error"])[:500])
                    choice = (c.get("choices") or [{}])[0] if c.get("choices") else {}
                    d = choice.get("delta") or {}
                    reasoning = d.get("reasoning_content") or d.get("reasoning")
                    for kind, text in (("reasoning", reasoning), ("content", d.get("content"))):
                        if text:
                            if ttft is None:
                                ttft = time.perf_counter() - t0
                            chunks += 1
                            self.delta.emit(kind, text)
                    finish = choice.get("finish_reason") or finish
                    usage = c.get("usage") or usage
                    timings = c.get("timings") or timings
        except urllib.error.HTTPError as e:
            detail = e.read()[:600].decode("utf-8", "replace")
            self.failed.emit(f"HTTP {e.code}: {detail}")
            return
        except Exception as e:
            if not self._cancel:
                self.failed.emit(f"{type(e).__name__}: {e}")
                return
        total = time.perf_counter() - t0
        ttft = ttft if ttft is not None else total
        tokens = (usage or {}).get("completion_tokens") or chunks
        gen = total - ttft
        self.done.emit(dict(
            ttft_s=round(ttft, 2), total_s=round(total, 2), completion_tokens=tokens,
            prompt_tokens=(usage or {}).get("prompt_tokens"),
            tok_s=round((tokens - 1) / gen, 1) if gen > 0 and tokens > 1 else None,
            peak_mem_gb=(timings or {}).get("peak_memory"), finish_reason=finish, cancelled=self._cancel))
