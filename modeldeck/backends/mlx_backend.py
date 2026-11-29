"""MLX backend (Apple Silicon): runs mlx_vlm.server (text, image, audio) or mlx_lm.server (text only)."""
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys

from .base import Backend, ModelInfo, hf_hub_dir, path_size_gb, short


class MLXBackend(Backend):
    key = "mlx"
    label = "MLX (Apple Silicon)"

    def _module(self):
        return "mlx_lm" if self.options.get("server") == "mlx_lm" else "mlx_vlm"

    _resolved = {}     # cache: (configured python, module) -> working interpreter

    def _candidates(self):
        """Configured Python first; otherwise every interpreter behind a server script on PATH, then this one."""
        cfg = (self.options.get("python") or "").strip()
        if cfg:
            return [os.path.expanduser(cfg)]
        out = []
        for d in os.environ.get("PATH", "").split(os.pathsep):
            script = os.path.join(d, f"{self._module()}.server")
            if not os.path.isfile(script):
                continue
            try:
                with open(script, "rb") as f:
                    first = f.readline().decode(errors="ignore").strip()
            except OSError:
                continue
            if first.startswith("#!"):
                interp = first[2:].strip().split()[0]
                if os.path.exists(interp) and interp not in out:
                    out.append(interp)
        if sys.executable not in out:
            out.append(sys.executable)
        return out

    def python(self) -> str:
        key = ((self.options.get("python") or "").strip(), self._module())
        return self._resolved.get(key) or self._candidates()[0]

    def detect(self):
        if sys.platform != "darwin" or platform.machine() != "arm64":
            return False, "MLX needs a Mac with Apple Silicon (M1 or later)."
        mod = self._module()
        key = ((self.options.get("python") or "").strip(), mod)
        problems = []
        for py in self._candidates():
            if not os.path.exists(py) and not shutil.which(py):
                problems.append(f"{py}: not found")
                continue
            try:   # really import the server: a package can be present but broken (missing dependencies)
                r = subprocess.run([py, "-c", f"import {mod}.server, importlib.metadata as m; print(m.version('{mod.replace('_', '-')}'))"],
                                   capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.TimeoutExpired) as e:
                problems.append(f"{py}: {e}")
                continue
            if r.returncode == 0:
                self._resolved[key] = py
                return True, f"{mod} {r.stdout.strip()} ready ({short(py)})"
            last = (r.stderr.strip().splitlines() or ["import failed"])[-1]
            problems.append(f"{short(py)}: {last[:160]}")
        pkg = mod.replace("_", "-")
        return False, (f"No working {pkg} found. Set 'Python with MLX' below to a Python that has it "
                       f"(e.g. a venv: python3 -m venv ~/mlx && ~/mlx/bin/pip install {pkg}).\n"
                       + "\n".join("- " + p for p in problems))

    def list_models(self):
        """MLX-ready models already in the Hugging Face cache. Any repo id can also be typed in (downloads on load)."""
        hub, out = hf_hub_dir(), []
        if not os.path.isdir(hub):
            return out
        for d in sorted(os.listdir(hub)):
            if not d.startswith("models--"):
                continue
            repo = d[len("models--"):].replace("--", "/", 1)
            snaps = os.path.join(hub, d, "snapshots")
            if not os.path.isdir(snaps):
                continue
            for s in sorted(os.listdir(snaps)):
                snap = os.path.join(snaps, s)
                cfg_path = os.path.join(snap, "config.json")
                files = os.listdir(snap)
                weights = [f for f in files if f.endswith(".safetensors")]
                if not os.path.exists(cfg_path) or not weights:
                    continue
                if any(not os.path.exists(os.path.join(snap, f)) for f in weights):   # broken / partial download
                    continue
                try:
                    cfg = json.load(open(cfg_path))
                except (OSError, ValueError):
                    cfg = {}
                quantized = "quantization" in cfg or "quantization_config" in cfg
                is_mlx = "mlx" in repo.lower() or "quantization" in cfg
                size = path_size_gb(snap)
                note = "" if is_mlx else "not an MLX conversion; may be large or unsupported"
                if not quantized and size > 6:
                    note = f"unquantized, {size:.0f} GB: likely too big for this Mac's memory"
                out.append(ModelInfo(id=repo, label=repo, size_gb=size,
                                     vision="vision_config" in cfg or os.path.exists(os.path.join(snap, "preprocessor_config.json")),
                                     audio="audio_config" in cfg or "omni" in repo.lower(), note=note))
                break
        out.sort(key=lambda m: (bool(m.note), m.label.lower()))
        return out

    def command(self, model, port):
        args = ["-m", f"{self._module()}.server", "--model", model, "--host", "127.0.0.1", "--port", str(port)]
        args += shlex.split(self.options.get("extra_args") or "")
        env = {"APC_ENABLED": "1" if self.options.get("prefix_cache") else "0"}
        if self.options.get("prefix_cache"):
            env["APC_DISK_ENABLED"] = "0"          # otherwise the cache can write up to 20 GB to disk
        return self.python(), args, env

    @staticmethod
    def _health(body):
        try:
            return json.loads((body or b"{}").decode("utf-8", "replace"), strict=False)
        except ValueError:
            return None

    def is_ready(self, status, body):
        if status != 200:
            return False
        data = self._health(body)
        if data is None:
            return True                      # mlx-lm's server: plain 200 means ready
        return data.get("model_ready", True) is not False

    def health_failure(self, status, body):
        data = self._health(body) or {}
        fails = data.get("preload_failures") or {}
        stage = (data.get("model_load_progress") or {}).get("stage")
        if not fails and stage != "failed":
            return None
        msgs = []
        for f in fails.values():
            err = str(f.get("error", "")) if isinstance(f, dict) else str(f)
            lines = [l.strip() for l in err.splitlines() if l.strip()]
            key = next((l for l in lines if "not found" in l.lower() or "memory" in l.lower()), "")
            msgs.append(" ".join(dict.fromkeys([lines[0] if lines else "load failed", key])).strip())
        return "Model failed to load: " + ("; ".join(msgs) or "unknown error (see Server log)")

    def health_progress(self, status, body):
        p = (self._health(body) or {}).get("model_load_progress") or {}
        stage, pct = p.get("stage"), p.get("stage_percent")
        if not stage or stage in ("ready", "failed"):
            return None
        return stage.replace("_", " ") + (f" {pct:.0f}%" if isinstance(pct, (int, float)) else "")
