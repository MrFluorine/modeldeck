"""Compare speed_eval.py result files side by side.

Usage: python compare_speed.py results/lfm3_speed.json results/qwen35_speed.json
"""
import json, sys

runs = [json.load(open(p)) for p in sys.argv[1:]]
labels = [r["label"] for r in runs]
row = lambda name, vals: print(f"{name:<34}" + "".join(f"{str(v):>16}" for v in vals))

print(f"{'':<34}" + "".join(f"{l:>16}" for l in labels))
for i, size in enumerate(["~50", "~800", "~3K", "~8K"]):
    ps = [r["prompt_sizes"][i] for r in runs]
    row(f"prompt {size}: tokens", [p["prompt_tokens"] for p in ps])
    row(f"prompt {size}: prefill tok/s", [p["prefill_tps"] for p in ps])
    row(f"prompt {size}: time to 1st token s", [p["ttft_s"] for p in ps])
    row(f"prompt {size}: decode tok/s", [p["decode_tps"] for p in ps])
    row(f"prompt {size}: peak memory GB", [p["peak_mem_gb"] for p in ps])
row("512-token answer: decode tok/s", [r["long_generation"]["decode_tps"] for r in runs])
row("512-token answer: wall s", [r["long_generation"]["wall_s"] for r in runs])
row("short prompt TTFT ms", [r["short_prompt_ttft_ms"] for r in runs])
row("image question s", [r["image_question_s"] for r in runs])
row("speech to text s", [r["speech_to_text"]["wall_s"] if isinstance(r["speech_to_text"], dict) else "n/a" for r in runs])
for i in range(3):
    row(f"{runs[0]['concurrency'][i]['parallel']} at once: total tok/s", [r["concurrency"][i]["total_tps"] for r in runs])
row("swap used before/after MB", [f"{r['swap_used_mb_before']:.0f}/{r['swap_used_mb_after']:.0f}" for r in runs])
