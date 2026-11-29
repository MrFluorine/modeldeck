"""Model backends. To add one, subclass Backend and list it in BACKENDS."""
from .base import Backend, ModelInfo
from .llamacpp_backend import LlamaCppBackend
from .mlx_backend import MLXBackend
from .ollama_backend import OllamaBackend

BACKENDS = {b.key: b for b in (MLXBackend, LlamaCppBackend, OllamaBackend)}


def make_backend(key: str, options: dict) -> Backend:
    return BACKENDS[key](options)
