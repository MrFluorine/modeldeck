"""Common pieces for model backends.

Every backend ends up as an OpenAI-compatible HTTP server (/v1/chat/completions). Backends that
manage a process (MLX, llama.cpp) build the command line; attach-only backends (Ollama) talk to a
server that is already running. Running models in their own process keeps the app alive when a
model crashes or runs out of memory.
"""
import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class ModelInfo:
    id: str                    # what the backend needs: repo id, file path or tag
    label: str                 # shown in the model list
    size_gb: float = None
    vision: bool = False
    audio: bool = False
    note: str = ""


class Backend:
    key = "base"
    label = "Base"
    manages_process = True     # False: attach to a server that is already running
    health_path = "/health"

    def __init__(self, options: dict):
        self.options = options or {}

    # --- discovery ---
    def detect(self):
        """Return (available: bool, message: str)."""
        return False, "not implemented"

    def list_models(self):
        return []

    # --- process ---
    def command(self, model: str, port: int):
        """Return (program, args, extra_env) to start an OpenAI-compatible server for `model`."""
        raise NotImplementedError

    def base_url(self, port):
        return f"http://127.0.0.1:{port}"

    def is_ready(self, status: int, body: bytes) -> bool:
        return status == 200

    def health_failure(self, status: int, body: bytes):
        """Return an error message if the server reports that loading failed (it may still answer /health)."""
        return None

    def health_progress(self, status: int, body: bytes):
        """Optional short progress text while loading, e.g. 'downloading 40%'."""
        return None

    # --- requests ---
    def api_model_name(self, model: str) -> str:
        return model

    def map_params(self, p: dict) -> dict:
        out = {"temperature": float(p.get("temperature", 0.7)), "top_p": float(p.get("top_p", 1.0)),
               "max_tokens": int(p.get("max_tokens", 1024))}
        if int(p.get("top_k") or 0) > 0:
            out["top_k"] = int(p["top_k"])
        stops = [s for s in (p.get("stop") or "").split("|") if s]
        if stops:
            out["stop"] = stops
        if p.get("seed") is not None:
            out["seed"] = int(p["seed"])
        return out

    def warmup(self, base_url: str, model: str):
        """Optional request that loads the model (attach-only backends). Return (url, json_body) or None."""
        return None

    def unload(self, base_url: str, model: str):
        pass


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http_json(url: str, data=None, timeout: float = 3.0):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"} if body else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def path_size_gb(path: str) -> float:
    total = 0
    if os.path.isfile(path):
        return os.path.getsize(path) / 1e9
    for root, _, files in os.walk(path, followlinks=True):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total / 1e9


def hf_hub_dir() -> str:
    if os.environ.get("HF_HUB_CACHE"):
        return os.environ["HF_HUB_CACHE"]
    home = os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface"))
    return os.path.join(home, "hub")


def short(path) -> str:
    """Show paths under the home folder as ~/... (keeps usernames out of the UI and screenshots)."""
    home = os.path.expanduser("~")
    path = str(path)
    return "~" + path[len(home):] if path.startswith(home) else path
