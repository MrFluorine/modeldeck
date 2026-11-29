"""Compare ocr_eval.py result files side by side.

Usage: python compare_ocr.py results/lfm3_ocr.json results/qwen35_ocr.json
"""
import json, sys

FIELDS = ["invoice_number", "invoice_date", "vendor_name", "subtotal", "cgst_amount", "sgst_amount", "igst_amount",
          "total_gst_amount", "grand_total", "item_count", "item_amounts"]
runs = [json.load(open(p)) for p in sys.argv[1:]]
labels = [r["label"] for r in runs]

for kind in ("scanned", "digital"):
    print(f"\n=== {kind} invoices ===")
    print(f"{'field':<20}" + "".join(f"{l:>14}" for l in labels))
    for f in FIELDS:
        row = []
        for r in runs:
            vals = [x["scores"][f] for x in r["items"] if x["kind"] == kind and f in x["scores"]]
            if not vals:
                row.append("-")
            elif f == "item_amounts":
                row.append(f"{100 * sum(vals) / len(vals):.0f}%")
            else:
                row.append(f"{sum(vals)}/{len(vals)} {100 * sum(vals) / len(vals):3.0f}%")
        print(f"{f:<20}" + "".join(f"{c:>14}" for c in row))
    row, js, tm = [], [], []
    for r in runs:
        its = [x for x in r["items"] if x["kind"] == kind]
        allv = [v for x in its for k, v in x["scores"].items() if k != "item_amounts"]
        row.append(f"{100 * sum(allv) / max(len(allv), 1):.1f}%")
        js.append(f"{sum(x['valid_json'] for x in its)}/{len(its)}")
        tm.append(f"{sum(x['wall_s'] for x in its) / max(len(its), 1):.1f}s")
    print(f"{'OVERALL (fields)':<20}" + "".join(f"{c:>14}" for c in row))
    print(f"{'valid JSON':<20}" + "".join(f"{c:>14}" for c in js))
    print(f"{'avg time/invoice':<20}" + "".join(f"{c:>14}" for c in tm))
