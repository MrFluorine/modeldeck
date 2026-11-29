"""Ollama backend: attaches to a running Ollama (it manages its own models and memory)."""
import shutil
import urllib.error

from .base import Backend, ModelInfo, http_json


class OllamaBackend(Backend):
    key = "ollama"
    label = "Ollama"
    manages_process = False
    health_path = "/api/version"

    def url(self):
        return (self.options.get("url") or "http://127.0.0.1:11434").rstrip("/")

    def detect(self):
        try:
            v = http_json(self.url() + "/api/version", timeout=2)
            return True, f"Ollama {v.get('version', '')} running at {self.url()}"
        except (urllib.error.URLError, OSError, ValueError):
            if shutil.which("ollama"):
                return False, "Ollama is installed but not running. Open the Ollama app or run: ollama serve"
            return False, f"No Ollama at {self.url()}. Install it from https://ollama.com/download"

    def list_models(self):
        try:
            tags = http_json(self.url() + "/api/tags", timeout=3).get("models", [])
        except (urllib.error.URLError, OSError, ValueError):
            return []
        out = []
        for t in tags:
            name, caps = t.get("name"), []
            try:
                caps = http_json(self.url() + "/api/show", {"model": name}, timeout=3).get("capabilities") or []
            except (urllib.error.URLError, OSError, ValueError):
                pass
            out.append(ModelInfo(id=name, label=name, size_gb=(t.get("size") or 0) / 1e9,
                                 vision="vision" in caps, audio="audio" in caps))
        return out

    def base_url(self, port):
        return self.url()

    def warmup(self, base_url, model):
        # An empty generate request loads the model into memory and keeps it there for 30 minutes.
        return base_url + "/api/generate", {"model": model, "prompt": "", "keep_alive": "30m"}

    def unload(self, base_url, model):
        try:
            http_json(base_url + "/api/generate", {"model": model, "keep_alive": 0}, timeout=10)
        except (urllib.error.URLError, OSError, ValueError):
            pass

    def map_params(self, p):
        out = super().map_params(p)
        out.pop("top_k", None)       # not part of Ollama's OpenAI-compatible API
        return out
