"""llama.cpp backend: runs llama-server on a GGUF file (macOS, Windows, Linux; CPU or GPU)."""
import os
import shlex
import shutil
import subprocess
import sys

from .base import Backend, ModelInfo, hf_hub_dir, short

DEFAULT_DIRS = ["~/models", hf_hub_dir(), "~/.lmstudio/models", "~/.cache/lm-studio/models", "~/.cache/llama.cpp",
                "~/Library/Caches/llama.cpp", "~/AppData/Local/llama.cpp"]


class LlamaCppBackend(Backend):
    key = "llamacpp"
    label = "llama.cpp (GGUF)"

    def binary(self):
        b = os.path.expanduser((self.options.get("binary") or "llama-server").strip())
        if os.path.isfile(b):
            return b
        return shutil.which(b)

    def detect(self):
        b = self.binary()
        if not b:
            hint = {"darwin": "brew install llama.cpp", "win32": "winget install llama.cpp"}.get(
                sys.platform, "install llama.cpp from your package manager or github.com/ggml-org/llama.cpp/releases")
            return False, f"llama-server not found. Install it ({hint}) or set its path below."
        try:
            v = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=15)
            ver = (v.stdout + v.stderr).strip().splitlines()[0] if (v.stdout + v.stderr).strip() else ""
        except (OSError, subprocess.TimeoutExpired):
            ver = ""
        return True, f"llama-server found ({short(b)}) {ver}".strip()

    def dirs(self):
        extra = [d.strip() for d in (self.options.get("model_dirs") or "").split(";") if d.strip()]
        seen, out = set(), []
        for d in extra + DEFAULT_DIRS:
            d = os.path.expanduser(d)
            if d not in seen and os.path.isdir(d):
                seen.add(d)
                out.append(d)
        return out

    def list_models(self):
        out, seen = [], set()
        for base in self.dirs():
            base_depth = base.rstrip(os.sep).count(os.sep)
            for root, dirs, files in os.walk(base, followlinks=True):
                if root.count(os.sep) - base_depth >= 6:
                    dirs[:] = []
                ggufs = [f for f in files if f.lower().endswith(".gguf")]
                mmprojs = [f for f in ggufs if "mmproj" in f.lower()]
                for f in ggufs:
                    if f in mmprojs:
                        continue
                    path = os.path.join(root, f)
                    real = os.path.realpath(path)
                    if real in seen or real.endswith(".incomplete") or not os.path.exists(real):
                        continue
                    size = os.path.getsize(real) / 1e9
                    if size < 0.01:
                        continue
                    seen.add(real)
                    label = f
                    if "models--" in root:                       # Hugging Face cache: show the repo name
                        repo = root.split("models--", 1)[1].split(os.sep)[0].replace("--", "/", 1)
                        label = f"{repo} / {f}"
                    out.append(ModelInfo(id=path, label=label, size_gb=size, vision=bool(mmprojs),
                                         note="vision via mmproj" if mmprojs else ""))
        return sorted(out, key=lambda m: m.label.lower())

    def mmproj_for(self, model):
        if (self.options.get("mmproj") or "").strip():
            return os.path.expanduser(self.options["mmproj"].strip())
        folder = os.path.dirname(model)
        try:
            cands = [f for f in os.listdir(folder) if "mmproj" in f.lower() and f.lower().endswith(".gguf")]
        except OSError:
            return None
        return os.path.join(folder, sorted(cands)[0]) if cands else None

    def command(self, model, port):
        b = self.binary() or "llama-server"
        args = ["-m", os.path.expanduser(model), "--host", "127.0.0.1", "--port", str(port),
                "-c", str(int(self.options.get("ctx") or 8192)), "-ngl", str(int(self.options.get("gpu_layers") or 0)),
                "--jinja"]
        mm = self.mmproj_for(os.path.expanduser(model))
        if mm:
            args += ["--mmproj", mm]
        args += shlex.split(self.options.get("extra_args") or "")
        return b, args, {}

    def api_model_name(self, model):
        return os.path.basename(model)
