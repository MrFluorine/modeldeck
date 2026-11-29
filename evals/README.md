# Local model eval: LFM3-Omni-2B vs other small models

Tests that run against any OpenAI-compatible server on `http://127.0.0.1:8080`.
They use only the Python standard library, so any Python 3 works (for example `~/lfm3/bin/python`).

| Script | What it tests | Runtime on M2 8GB |
|---|---|---|
| `real_doc_eval.py` | 22 questions over *The Adventures of Sherlock Holmes*: details, arithmetic, facts early/middle/late in the context, cross-story links, and questions whose answer is **not** in the given text (tests guessing from memory). Context S is about 11K tokens, context M about 32K tokens. | ~25 min |
| `reasoning_eval.py` | 56 questions in 3 difficulty levels across Maths, Physics, Chemistry, Philosophy and Logic & puzzles, run "answer only" and "step by step". Numbers are scored within a tolerance, multiple choice by letter. | ~5–10 min |
| `tool_eval.py` | 17 tool-calling tasks in 3 levels with a 12-tool toolbox and simulated tool results: single calls, relative dates, parallel calls, knowing when not to call, nested arguments, multi-step chains that must use earlier results, asking for missing info, and reporting a tool error honestly. | ~2–4 min |
| `ocr_eval.py` | Invoice OCR: 44 real invoices from `invoice-extraction` (all 22 true scans plus 22 digital ones, all sent as images), scored field by field against the GT JSON: invoice number, date, vendor, subtotal, CGST/SGST/IGST, total GST, grand total, line-item count and amounts. | ~15–25 min |
| `speed_eval.py` | Speed and memory: prompt processing and time to first token at ~50/800/3K/8K tokens, generation speed, image and speech latency, 1/2/4 requests at once, peak memory, swap. | ~5 min |
| `compare.py` | Side-by-side table of two or more Sherlock result files. | instant |
| `compare_reasoning.py` | Side-by-side table of reasoning results by subject and level. | instant |
| `compare_tools.py` | Side-by-side table of tool-calling results. | instant |
| `compare_ocr.py` | Side-by-side table of OCR field accuracy, scanned vs digital. | instant |
| `compare_speed.py` | Side-by-side table of speed results. | instant |

Every expected answer in `real_doc_eval.py` was checked against `sherlock.txt` (line numbers are in the code
comments), and every numeric answer in `reasoning_eval.py` was computed independently in Python.
The script refuses to run if `sherlock.txt` changes, so every model sees exactly the same text.

## Run on a model

Start the server for the model (stop any other server on port 8080 first), then run the speed test **first**,
on a freshly started server and a Mac that has been idle for ~10 minutes. The server's peak-memory number is
the highest since it started, and a MacBook Air (no fan) slows down under long sustained load, so speed
measured after the other tests reads low.

```bash
~/lfm3/bin/python speed_eval.py --model <model-id> --label <name>
~/lfm3/bin/python reasoning_eval.py --model <model-id> --label <name>
~/lfm3/bin/python real_doc_eval.py --model <model-id> --label <name>
~/lfm3/bin/python tool_eval.py --model <model-id> --label <name>
~/lfm3/bin/python ocr_eval.py --model <model-id> --label <name>
```

Results go to `results/<name>.json`, `results/<name>_reasoning.json`, `results/<name>_tools.json`, `results/<name>_ocr.json` and `results/<name>_speed.json`.

### Qwen3.5-2B

```bash
~/lfm3/bin/python -m mlx_vlm.server --model mlx-community/Qwen3.5-2B-4bit --host 127.0.0.1 --port 8080
```

If mlx-vlm cannot load it, `pip install mlx-lm` and use
`mlx_lm.server --model mlx-community/Qwen3.5-2B-4bit --host 127.0.0.1 --port 8080` instead.

Qwen models can have a "thinking" mode. For a like-for-like comparison with LFM3 (which returned no separate
reasoning), run with thinking off:

```bash
~/lfm3/bin/python speed_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35 --extra '{"chat_template_kwargs":{"enable_thinking":false}}'
~/lfm3/bin/python real_doc_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35 --extra '{"chat_template_kwargs":{"enable_thinking":false}}'
~/lfm3/bin/python reasoning_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35 --extra '{"chat_template_kwargs":{"enable_thinking":false}}'
~/lfm3/bin/python tool_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35 --extra '{"chat_template_kwargs":{"enable_thinking":false}}'
~/lfm3/bin/python ocr_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35 --extra '{"chat_template_kwargs":{"enable_thinking":false}}'
```

Whether this switch is honoured depends on the server and the model's chat template; check that answers have no
long reasoning before them. Any `<think>...</think>` block is stripped before scoring. If you run with thinking
on, raise `--max-tokens` (e.g. 2000) so answers are not cut off.

## Compare

```bash
~/lfm3/bin/python compare.py results/lfm3.json results/qwen35.json
~/lfm3/bin/python compare_reasoning.py results/lfm3_reasoning.json results/qwen35_reasoning.json
~/lfm3/bin/python compare_tools.py results/lfm3_tools.json results/qwen35_tools.json
~/lfm3/bin/python compare_ocr.py results/lfm3_ocr.json results/qwen35_ocr.json
~/lfm3/bin/python compare_speed.py results/lfm3_speed.json results/qwen35_speed.json
```

## Invoice OCR data

`ocr_data/` holds page images of real invoices copied from `~/Projects/invoice-extraction`, plus their ground
truth in `ocr_data/manifest.json`. Treat it as confidential like the originals. It was built once with:

```bash
python prepare_ocr.py ~/Projects/invoice-extraction   # needs: pip install pymupdf
```

Pages are rendered at 150 DPI, up to 3 pages per invoice. The digital sample uses a fixed random seed, so a
rebuild selects the same invoices. The ground truth JSONs were themselves produced with model help (they include
a `reasoning` field), so an occasional "miss" may be a ground-truth error; check disagreements by eye.

## Notes

- Temperature is 0 for every request, so reruns should give the same answers.
- Tool calling depends on the server parsing the model's tool-call format into `tool_calls`. If a model writes
  the call as plain text instead, `tool_eval.py` notes it as "tool call written as text" so you can tell a parser
  problem apart from a model mistake.
- Prompt caching: LFM3 was tested with the server's prefix cache OFF (the default). Start every model the
  same way. To turn it on, start the server with `APC_ENABLED=1 APC_DISK_ENABLED=0` in front of the command
  (without `APC_DISK_ENABLED=0` the cache also writes up to 20 GB to disk).
- Memory on 8 GB Macs: Qwen3.5-2B ran out of memory on a scanned invoice (one request ran 6.5 minutes, then
  the server died). `ocr_eval.py` now limits each invoice to `--timeout` seconds (default 300) and stops at
  once if the server dies, keeping what it finished. Close other apps before running OCR.
- Run one test at a time; running two at once on the same server slows both and skews timings.
- Timing numbers are only comparable on the same machine with similar other apps open.
- Scoring uses regex checks on the answer; a correct answer in an unusual form can be marked wrong. Check the
  "Answers that differ" list in `compare.py` output by eye.
