"""Speed and memory benchmark for a local OpenAI-compatible server.

Measures, with streaming requests so it works on any server:
  - prompt processing speed and time to first token at ~50, ~800, ~3K and ~8K prompt tokens
  - generation speed (short and 512-token answers)
  - image question latency (assets/sign.png) and speech-to-text latency (assets/speech.wav, skipped if unsupported)
  - total throughput with 1, 2 and 4 requests at once
  - server-reported peak memory (mlx-vlm only) and macOS swap before/after

Usage:
    python speed_eval.py --model <model id> --label <name>
    python compare_speed.py results/lfm3_speed.json results/qwen35_speed.json
Close other heavy apps first; results depend on what else is running.
"""
import argparse, base64, json, os, re, statistics as st, subprocess, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
FILLER = ("The history of the Indian railway network spans more than a century and a half, "
          "connecting cities, villages, ports and markets across a vast and varied land. ")
REPS = 3


def swap_used_mb():
    try:
        s = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
        return float(re.search(r"used = ([\d.]+)M", s).group(1))
    except Exception:
        return None


class Client:
    def __init__(self, url, model, extra):
        self.url, self.model, self.extra = url, model, extra

    def stream(self, messages, max_tokens, temperature=0.0):
        """Returns dict: ttft, total, chunks, prompt_tokens, completion_tokens, peak_mem."""
        body = dict(model=self.model, messages=messages, max_tokens=max_tokens, temperature=temperature, stream=True,
                    stream_options={"include_usage": True}, **self.extra)
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        t0 = time.perf_counter()
        ttft, chunks, usage, timings = None, 0, None, None
        with urllib.request.urlopen(req, timeout=1800) as r:
            for line in r:
                line = line.decode("utf-8", "ignore").strip()
                if not line.startswith("data:") or line == "data: [DONE]":
                    continue
                c = json.loads(line[5:])
                delta = ((c.get("choices") or [{}])[0].get("delta") or {})
                if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    chunks += 1
                usage = c.get("usage") or usage
                timings = c.get("timings") or timings
        total = time.perf_counter() - t0
        return dict(ttft=ttft or total, total=total, chunks=chunks,
                    prompt_tokens=(usage or {}).get("prompt_tokens"),
                    completion_tokens=(usage or {}).get("completion_tokens") or chunks,
                    peak_mem=(timings or {}).get("peak_memory"))

    def once(self, messages, max_tokens, temperature=0.7):
        body = dict(model=self.model, messages=messages, max_tokens=max_tokens, temperature=temperature, **self.extra)
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=1800).read())


def decode_tps(m):
    gen_time = m["total"] - m["ttft"]
    return (m["completion_tokens"] - 1) / gen_time if gen_time > 0 and m["completion_tokens"] > 1 else None


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--extra", default="{}", help="extra JSON merged into each request")
    args = ap.parse_args()
    cl = Client(args.url, args.model, json.loads(args.extra))
    res = dict(model=args.model, label=args.label, started=time.strftime("%Y-%m-%d %H:%M:%S"),
               swap_used_mb_before=swap_used_mb(), prompt_sizes=[])

    cl.stream([{"role": "user", "content": "Hi"}], 8)   # warm-up

    print("## Prompt processing and generation (median of 3, temperature 0)")
    print(f"{'prompt tok':>10} {'prefill tok/s':>14} {'TTFT s':>8} {'decode tok/s':>13} {'peak mem GB':>12}")
    for reps in (1, 25, 100, 250):
        prompt = FILLER * reps + "\n\nSummarise the passage above in exactly three sentences."
        runs = [cl.stream([{"role": "user", "content": prompt}], 128) for _ in range(REPS)]
        ptok = med([r["prompt_tokens"] for r in runs])
        row = dict(prompt_tokens=ptok, ttft_s=med([r["ttft"] for r in runs]),
                   prefill_tps=med([r["prompt_tokens"] / r["ttft"] for r in runs if r["prompt_tokens"]]),
                   decode_tps=med([decode_tps(r) for r in runs]),
                   peak_mem_gb=max([r["peak_mem"] for r in runs if r["peak_mem"]], default=None))
        res["prompt_sizes"].append(row)
        print(f"{str(row['prompt_tokens']):>10} {str(row['prefill_tps']):>14} {row['ttft_s']:>8} "
              f"{str(row['decode_tps']):>13} {str(row['peak_mem_gb']):>12}", flush=True)

    runs = [cl.stream([{"role": "user", "content": "Write a detailed 600-word short story about a robot learning to cook "
                                                    "biryani in Mumbai."}], 512, temperature=0.7) for _ in range(REPS)]
    res["long_generation"] = dict(tokens=med([r["completion_tokens"] for r in runs]),
                                  decode_tps=med([decode_tps(r) for r in runs]), wall_s=med([r["total"] for r in runs]))
    print(f"\n## 512-token answer: {res['long_generation']}")

    runs = [cl.stream([{"role": "user", "content": "Give me one tip for staying focused."}], 64) for _ in range(REPS)]
    res["short_prompt_ttft_ms"] = round(med([r["ttft"] for r in runs]) * 1000)
    print(f"## Time to first token, short prompt: {res['short_prompt_ttft_ms']} ms")

    img = base64.b64encode(open(os.path.join(HERE, "assets", "sign.png"), "rb").read()).decode()
    try:
        runs = [cl.stream([{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
            {"type": "text", "text": "What does the sign say?"}]}], 40) for _ in range(REPS)]
        res["image_question_s"] = med([r["total"] for r in runs])
    except Exception as e:
        res["image_question_s"] = f"unsupported: {str(e)[:80]}"
    print(f"## Image question (640x320): {res['image_question_s']} s")

    aud = base64.b64encode(open(os.path.join(HERE, "assets", "speech.wav"), "rb").read()).decode()
    try:
        outs, walls = [], []
        for _ in range(REPS):
            t0 = time.perf_counter()
            r = cl.once([{"role": "system", "content": "Perform ASR in English."},
                         {"role": "user", "content": [{"type": "input_audio",
                                                       "input_audio": {"data": aud, "format": "wav"}}]}], 60, 0.0)
            walls.append(time.perf_counter() - t0)
            outs.append(r["choices"][0]["message"]["content"])
        res["speech_to_text"] = dict(wall_s=med(walls), text=outs[0])
    except Exception as e:
        res["speech_to_text"] = f"unsupported: {str(e)[:80]}"
    print(f"## Speech to text (3.5 s clip): {res['speech_to_text']}")

    print("\n## Requests at once (256 max tokens each)")
    res["concurrency"] = []
    for n in (1, 2, 4):
        t0 = time.perf_counter()
        with ThreadPoolExecutor(n) as ex:
            outs = list(ex.map(lambda i: cl.once([{"role": "user", "content":
                                                   f"Write a 250-word essay about the monsoon, angle #{i}."}], 256), range(n)))
        wall = time.perf_counter() - t0
        toks = sum(o["usage"]["completion_tokens"] for o in outs)
        row = dict(parallel=n, tokens=toks, wall_s=round(wall, 1), total_tps=round(toks / wall, 1),
                   per_request_tps=round(toks / wall / n, 1))
        res["concurrency"].append(row)
        print(f"  {n} at once: {toks} tokens in {wall:.1f}s -> {row['total_tps']} tok/s total, "
              f"{row['per_request_tps']} tok/s each", flush=True)

    res["swap_used_mb_after"] = swap_used_mb()
    print(f"\nswap used: {res['swap_used_mb_before']} MB before, {res['swap_used_mb_after']} MB after")
    out = os.path.join(HERE, "results", f"{args.label}_speed.json")
    json.dump(res, open(out, "w"), indent=2, ensure_ascii=False)
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
