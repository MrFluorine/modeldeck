"""Settings, presets and chat history, stored as JSON in the per-user app data folder."""
import copy
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

APP = "ModelDeck"
APP_ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Per-user folder: macOS ~/Library/Application Support/ModelDeck, Windows %APPDATA%/ModelDeck,
    Linux ~/.config/modeldeck. MODELDECK_HOME overrides it (useful for testing)."""
    if os.environ.get("MODELDECK_HOME"):
        base = Path(os.environ["MODELDECK_HOME"]).expanduser()
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / APP
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "modeldeck"
    base.mkdir(parents=True, exist_ok=True)
    return base


DEFAULT_SETTINGS = {
    "theme": "hacker",
    "opacity": 0.78,
    "font_size": 13,
    "backend": "mlx",
    "model": "",
    "system_prompt": "You are a helpful assistant.",
    "params": {"temperature": 0.7, "top_p": 0.95, "top_k": 0, "max_tokens": 1024, "stop": "", "seed": None},
    "extra_json": "{}",
    "context_tokens": 8192,          # budget for MLX / Ollama; llama.cpp uses its own context size setting
    "latest_media_only": True,       # send images/audio with the newest message only
    "memory_enabled": True,
    "token_ratio": 0.30,             # learned tokens-per-character, updated from server reports
    "backend_options": {
        "mlx": {"python": "", "server": "mlx_vlm", "prefix_cache": False, "extra_args": ""},
        "llamacpp": {"binary": "llama-server", "model_dirs": "", "ctx": 8192, "gpu_layers": 99,
                     "mmproj": "", "extra_args": ""},
        "ollama": {"url": "http://127.0.0.1:11434"},
    },
    "evals_dir": str(APP_ROOT / "evals"),
    "geometry": None,
}


def _merge(defaults, saved):
    out = copy.deepcopy(defaults)
    for k, v in (saved or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_settings() -> dict:
    return _merge(DEFAULT_SETTINGS, _read(data_dir() / "settings.json", {}))


def save_settings(settings: dict):
    _write(data_dir() / "settings.json", settings)


# ---------------- presets ----------------
def load_presets() -> list:
    return _read(data_dir() / "presets.json", [])


def save_presets(presets: list):
    _write(data_dir() / "presets.json", presets)


# ---------------- long-term memory ----------------
def load_memory() -> list:
    return _read(data_dir() / "memory.json", [])


def save_memory(facts: list):
    _write(data_dir() / "memory.json", facts)


def add_memory(text: str) -> list:
    facts = load_memory()
    text = text.strip()
    if text and text.lower() not in {f["text"].lower() for f in facts}:
        facts.append({"text": text, "created": time.time()})
        save_memory(facts)
    return facts


# ---------------- conversations ----------------
def _conv_dir() -> Path:
    d = data_dir() / "conversations"
    d.mkdir(exist_ok=True)
    return d


def attachments_dir() -> Path:
    d = data_dir() / "attachments"
    d.mkdir(exist_ok=True)
    return d


def new_conversation() -> dict:
    now = time.time()
    return {"id": uuid.uuid4().hex[:12], "title": "New chat", "created": now, "updated": now, "messages": []}


def save_conversation(conv: dict):
    conv["updated"] = time.time()
    _write(_conv_dir() / f"{conv['id']}.json", conv)


def list_conversations() -> list:
    convs = []
    for p in _conv_dir().glob("*.json"):
        c = _read(p, None)
        if c and c.get("messages"):
            convs.append({"id": c["id"], "title": c.get("title", "Chat"), "updated": c.get("updated", 0)})
    return sorted(convs, key=lambda c: -c["updated"])


def load_conversation(conv_id: str):
    return _read(_conv_dir() / f"{conv_id}.json", None)


def delete_conversation(conv_id: str):
    try:
        (_conv_dir() / f"{conv_id}.json").unlink()
    except OSError:
        pass


def store_attachment(src: str) -> str:
    """Copy an attached file into the app data folder so saved chats keep working."""
    dst = attachments_dir() / f"{uuid.uuid4().hex[:8]}_{Path(src).name}"
    shutil.copy2(src, dst)
    return str(dst)


def export_markdown(conv: dict) -> str:
    lines = [f"# {conv.get('title', 'Chat')}", ""]
    if conv.get("model"):
        lines += [f"*Model: {conv['model']} ({conv.get('backend', '')})*", ""]
    if conv.get("system_prompt"):
        lines += ["**System:** " + conv["system_prompt"], ""]
    for m in conv["messages"]:
        who = "You" if m["role"] == "user" else "Model"
        lines += [f"### {who}", ""]
        for a in m.get("attachments", []):
            lines.append(f"*[{a['kind']}: {a['name']}]*")
        lines += [m.get("content", ""), ""]
    return "\n".join(lines)
