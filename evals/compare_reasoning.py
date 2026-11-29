"""Compare reasoning_eval.py result files side by side.

Usage: python compare_reasoning.py results/lfm3_reasoning.json results/qwen35_reasoning.json
"""
import json, sys

runs = [json.load(open(p)) for p in sys.argv[1:]]
labels = [r["label"] for r in runs]
subjects = ["Maths", "Physics", "Chemistry", "Philosophy", "Logic", "ALL"]
modes = sorted({x["mode"] for r in runs for x in r["items"]}, key=lambda m: m != "direct")


def cell(items, subj, lvl):
    sel = [x for x in items if (subj == "ALL" or x["subject"] == subj) and (lvl is None or x["level"] == lvl)]
    return f"{sum(x['ok'] for x in sel)}/{len(sel)}" if sel else "-"


for mode in modes:
    print(f"\n=== mode: {mode} ===")
    print(f"{'subject':<12}{'level':<7}" + "".join(f"{l:>12}" for l in labels))
    for subj in subjects:
        for lvl in (1, 2, 3, None):
            row = [cell([x for x in r["items"] if x["mode"] == mode], subj, lvl) for r in runs]
            print(f"{subj if lvl in (1, None) and subj else '':<12}{('L' + str(lvl)) if lvl else 'all':<7}"
                  + "".join(f"{c:>12}" for c in row))
    secs = [sum(x["wall_s"] for x in r["items"] if x["mode"] == mode) for r in runs]
    toks = [sum(x.get("out_tokens") or 0 for x in r["items"] if x["mode"] == mode) for r in runs]
    print(f"{'total time':<19}" + "".join(f"{s:>11.0f}s" for s in secs))
    print(f"{'output tokens':<19}" + "".join(f"{t:>12}" for t in toks))

print("\nQuestions where the models disagree:")
by = [{(x["mode"], x["id"]): x for x in r["items"]} for r in runs]
for key in by[0]:
    oks = [b[key]["ok"] if key in b else None for b in by]
    if len(set(oks)) > 1:
        print(f"  {key[0]:<7}{key[1]:<6}" + " | ".join(
            f"{l}: {'PASS' if b[key]['ok'] else 'fail'} {b[key]['answer'][:35]!r}" for l, b in zip(labels, by) if key in b))
