"""Compare tool_eval.py result files side by side.

Usage: python compare_tools.py results/lfm3_tools.json results/qwen35_tools.json
"""
import json, sys

runs = [json.load(open(p)) for p in sys.argv[1:]]
labels = [r["label"] for r in runs]
by = [{x["id"]: x for x in r["items"]} for r in runs]

print(f"{'id':<5}{'lvl':<4}{'category':<28}" + "".join(f"{l:>16}" for l in labels))
for x in runs[0]["items"]:
    cells = []
    for b in by:
        y = b.get(x["id"])
        cells.append("-" if y is None else f"{'PASS' if y['ok'] else 'fail'} {y['wall_s']:>5.1f}s")
    print(f"{x['id']:<5}L{x['level']:<3}{x['cat']:<28}" + "".join(f"{c:>16}" for c in cells))
print()
for lvl in (1, 2, 3, None):
    row = []
    for r in runs:
        sel = [x for x in r["items"] if lvl is None or x["level"] == lvl]
        row.append(f"{sum(x['ok'] for x in sel)}/{len(sel)}")
    print(f"{('Level ' + str(lvl)) if lvl else 'TOTAL':<37}" + "".join(f"{c:>16}" for c in row))

print("\nFailure notes:")
for label, r in zip(labels, runs):
    for x in r["items"]:
        if not x["ok"]:
            print(f"  {label:<10}{x['id']:<5}{'; '.join(x['notes']) or 'wrong tool or arguments'}")
