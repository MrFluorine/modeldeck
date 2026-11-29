"""Side-by-side comparison of real_doc_eval.py result files.

Usage: python compare.py results/lfm3.json results/qwen35.json
"""
import json, sys

runs = [json.load(open(p)) for p in sys.argv[1:]]
labels = [r["label"] for r in runs]
by_id = [{x["id"]: x for x in r["items"]} for r in runs]
ids = [x["id"] for x in runs[0]["items"]]

print(f"{'id':<5}{'tag':<28}" + "".join(f"{l:>14}" for l in labels))
for i in ids:
    tag = by_id[0][i]["tag"]
    cells = []
    for m in by_id:
        x = m.get(i)
        cells.append("-" if x is None else f"{'PASS' if x['ok'] else 'fail'} {x['wall_s']:>5.0f}s")
    print(f"{i:<5}{tag:<28}" + "".join(f"{c:>14}" for c in cells))

print()
for ctx in sorted({x["ctx"] for x in runs[0]["items"]}):
    row = []
    for r in runs:
        its = [x for x in r["items"] if x["ctx"] == ctx]
        row.append(f"{sum(x['ok'] for x in its)}/{len(its)}")
    print(f"Context {ctx:<29}" + "".join(f"{c:>14}" for c in row))
for kind in ("fact", "absent"):
    row = []
    for r in runs:
        its = [x for x in r["items"] if x["kind"] == kind]
        row.append(f"{sum(x['ok'] for x in its)}/{len(its)}")
    print(f"{'facts found' if kind == 'fact' else 'refused to guess':<37}" + "".join(f"{c:>14}" for c in row))
row = []
for r in runs:
    its = r["items"]
    row.append(f"{sum(x['ok'] for x in its)}/{len(its)}")
print(f"{'TOTAL':<37}" + "".join(f"{c:>14}" for c in row))
row = [f"{sum(x['wall_s'] for x in r['items']) / len(r['items']):.0f}s" for r in runs]
print(f"{'avg seconds per question':<37}" + "".join(f"{c:>14}" for c in row))

print("\nAnswers that differ:")
for i in ids:
    oks = [m[i]["ok"] if i in m else None for m in by_id]
    if len(set(oks)) > 1:
        print(f"  {i}: " + " | ".join(f"{l}: {m[i]['answer'][:60]!r}" for l, m in zip(labels, by_id) if i in m))
