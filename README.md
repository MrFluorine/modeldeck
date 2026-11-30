# ModelDeck

A desktop app for running local language models on macOS, Windows and Linux. Load a model through
**MLX**, **llama.cpp** or **Ollama**, chat with it (text, images, audio), tune the system prompt and
sampling, watch your machine in real time, and benchmark models with the built-in test suite.

Pick the **Hacker** theme for a see-through, green-on-black terminal look, or the frosted
**Midnight Glass** and **Light Glass** themes with bevelled buttons and icons.

![Hacker theme: see-through chat](docs/screenshots/chat_hacker.png)

| Real-time System tab | Midnight Glass | Light Glass |
|---|---|---|
| ![System](docs/screenshots/system_hacker.png) | ![Midnight](docs/screenshots/chat_midnight.png) | ![Light](docs/screenshots/chat_light.png) |

*(The see-through screenshots were taken off-screen and placed over a sample background.)*

## Features

- **Any of three backends**
  - MLX (Apple Silicon): `mlx-vlm` for text, images and audio, or `mlx-lm` for text only.
  - llama.cpp: any `.gguf` file, on CPU or GPU, on every OS. A matching `mmproj` file next to the
    model enables vision.
  - Ollama: attach to a running Ollama and pick from its models.
- **Each model runs in its own process.** If a model crashes or runs out of memory, ModelDeck keeps
  running and tells you why.
- **Voice messages:** click **Record**, speak, and click Stop (or Send). The recording is sent at once
  with any typed text; Esc cancels. Needs a model that takes audio, such as LFM3-Omni. Recording uses
  `sounddevice` (PortAudio); on Linux install PortAudio (`sudo apt install libportaudio2`) if it's
  missing. macOS asks for microphone permission on first use.
- **Chat:** answers stream in, there's a Stop button, images can be attached, and
  replies render as Markdown. Each reply shows tokens/s, time to first token, token counts and the
  server's peak memory.
- **System prompt** editor with templates, including **Hani**, a cheerful persona that stays accurate.
- **Conversation memory**
  - Within a chat, the whole history is sent, trimmed to a token budget (oldest turns go first; images
    and audio are sent with the newest message only). The estimate is calibrated against what the
    server reports.
  - Across chats, the **Memory** tab holds facts that are added to every request. In the chat box,
    `/remember <fact>`, `/forget <number or text>` and `/memory` manage them. **Parameters:** temperature, top-p, top-k, max tokens,
  stop words, seed, plus raw extra JSON for backend-specific options (for example
  `{"chat_template_kwargs": {"enable_thinking": true}}`).
- **Presets** save a backend, model, prompt and parameters together.
- **Flexible layout.**
  - Collapse the left or right panel with the toggles in the status bar or title bar, Ctrl/⌘+B (left)
    or Ctrl/⌘+Alt+B (right), or by dragging a divider shut.
  - With the right panel collapsed, drag **System**, **Evals** or **Server log** to the right edge to
    dock it beside the chat, and drag it back to the centre tab bar to return it.
  - Expanding the right panel sends docked tabs back automatically.
  - The layout is remembered between launches.
- **Chat history** is saved automatically, can be reopened, and can be exported to Markdown.
- **Real-time System tab**
  - CPU: usage per core (P/E cores on Apple Silicon), total, frequency and load average.
  - Memory: RAM, swap and free disk space.
  - GPU: Apple Silicon usage and memory, or NVIDIA via `nvidia-smi`.
  - The model server's CPU, memory, threads and uptime, and the apps using the most memory.
- **Evals tab** runs the test suite in `evals/` against the loaded model:
  - speed and memory
  - reasoning: 56 questions in 3 levels covering maths, physics, chemistry, philosophy and logic
  - long-document QA
  - tool calling
  - invoice OCR

  Results are saved, and two runs can be compared side by side.

## Install and run

You need Python 3.10 or newer.

**macOS / Linux**

```bash
./run.sh
```

**Windows**

```bat
run.bat
```

The first run creates `.venv/` and installs PySide6 and psutil (about 1 GB). To run it manually:
`python -m venv .venv`, install with `.venv/bin/pip install -r requirements.txt`, then start with
`.venv/bin/python -m modeldeck`.

### Windows without Python: ModelDeck.exe

Every push builds a standalone Windows version on GitHub Actions. To download it:

1. Open the repository's **Actions** tab and pick the latest green **CI** run.
2. Download **ModelDeck-windows** and unzip it.
3. Run `ModelDeck\ModelDeck.exe`.

The Evals tab still needs Python installed, because the tests are Python scripts. The same workflow also
tests the app on Windows, macOS and Linux (`tests/ci_smoke.py`, which needs no model) and saves screenshots
from each OS.

## Backends

ModelDeck doesn't bundle any inference engine. Install the ones you want, and the **Model** tab will
detect them.

| Backend | Install | Notes |
|---|---|---|
| MLX (Mac, Apple Silicon) | `python3 -m venv ~/mlx && ~/mlx/bin/pip install mlx-vlm` | Set **Python with MLX** to `~/mlx/bin/python`. Models load by Hugging Face repo id (e.g. `mlx-community/Qwen3.5-2B-4bit`) and download on first load. |
| llama.cpp (all OSes) | macOS `brew install llama.cpp` · Windows `winget install llama.cpp` · Linux: package manager or [releases](https://github.com/ggml-org/llama.cpp/releases) | Finds `.gguf` files in `~/models`, the Hugging Face cache and LM Studio's folder; add more under **Model folders**. |
| Ollama (all OSes) | [ollama.com/download](https://ollama.com/download), then `ollama pull <model>` | ModelDeck attaches to `http://127.0.0.1:11434`. |

**Detection really imports the MLX server**, so a broken install (for example, missing dependencies)
is reported with the actual error instead of failing later.

## Where things are stored

| OS | Folder |
|---|---|
| macOS | `~/Library/Application Support/ModelDeck/` |
| Windows | `%APPDATA%\ModelDeck\` |
| Linux | `~/.config/modeldeck/` |

That folder holds `settings.json`, `presets.json`, `conversations/` and `attachments/`. Set
`MODELDECK_HOME` to use a different folder.

## Tips and limits

- **8 GB machines.** Keep models at about 4B parameters (4-bit) or smaller, and keep the context
  window modest. Watch **Swap** in the System tab: if it keeps climbing, the model is too big.
- **Full screen.** On macOS every theme uses real window controls: the green button (or ⌃⌘F) opens
  full screen in its own Space. On Windows and Linux, press F11.
- **Glass.** The glass themes are tinted and see-through, not blurred; Qt cannot blur what is behind
  the window. On Windows and Linux they use a solid background.
- **Transparency.** The Hacker theme's see-through window works on macOS and Windows. On Linux it
  needs a compositing window manager (most desktops have one). Change opacity in **Look**.
- **Frameless window (Windows/Linux, Hacker theme).** Drag the title bar to move the window,
  double-click it to maximise, and use the bottom-right corner to resize.
- **GPU readings.** Apple Silicon GPU readings come from `ioreg`, and NVIDIA readings from
  `nvidia-smi`. Other GPUs (AMD, Intel) show as n/a.
- **Server memory.** On Apple Silicon, model weights live in GPU memory, so the server's resident
  memory looks small; see "gpu mem" instead.
- **Prefix cache** (MLX option) speeds up repeated long prompts. It's off by default; the disk cache
  stays disabled either way.

## Evals

`evals/` is the benchmark suite. Its README covers each test and the LFM3-vs-Qwen3.5 results.
`evals/ocr_data/` and `evals/results/` hold private data (invoice images, model answers) and are
excluded by `.gitignore`.

## Development

```
modeldeck/
  app.py              entry point (python -m modeldeck [--theme hacker] [--screenshot out.png])
  store.py            settings, presets, chats, attachments (JSON in the app data folder)
  server.py           starts / watches / stops the model server process; crash and failed-load detection
  client.py           streaming OpenAI-compatible chat requests (runs off the UI thread)
  sysstats.py         memory figures for the status bar
  context.py          context-window trimming and long-term memory in the system prompt
  backends/           base.py + mlx, llama.cpp, ollama adapters (add one: subclass Backend, register it)
  ui/                 window, chat, panels, docking (draggable tabs), system monitor, themes, SVG icons
tests/
  smoke_backend.py    end-to-end test without the GUI (start, chat, image, audio, stop, unload, bad model)
  gui_demo.py         drives the real window off-screen and saves screenshots
  test_context.py     unit checks for trimming and memory (no model needed)
  memory_demo.py      live check: persona, memory recall in a new chat, trimming a long chat
  ci_smoke.py         cross-platform check used by CI (no model needed)
packaging/
  modeldeck_launcher.py   entry point for the PyInstaller .exe build
.github/workflows/ci.yml  tests on Windows/macOS/Linux, builds ModelDeck.exe
```

Run the backend test with:

```bash
.venv/bin/python tests/smoke_backend.py mlx LiquidAI/LFM3-Omni-2B-MLX-4bit --python ~/mlx/bin/python
```

To add a backend, subclass `Backend` in `modeldeck/backends/`:
- Implement `detect`, `list_models` and `command`. For an attach-only backend, implement `warmup` instead of `command`.
- Optionally implement `health_failure` and `health_progress`.
- Add it to `BACKENDS`.

Anything that serves `/v1/chat/completions` will work.

## License

ModelDeck is released under the [MIT License](LICENSE). Qt for Python (PySide6) is used under the LGPL.
`evals/sherlock.txt` is a public-domain text from Project Gutenberg.
