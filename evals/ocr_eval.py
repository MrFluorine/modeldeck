"""Invoice OCR / extraction accuracy on page images, scored field by field against ground truth.

Run prepare_ocr.py once first. Each invoice's pages (up to 3) are sent as images in one request;
the model must return JSON. Scoring:
  invoice_number   letters and digits only, case-insensitive, must be equal
  invoice_date     YYYY-MM-DD, must be equal
  vendor_name      similarity >= 0.8 after normalising (Pvt/Ltd/punctuation removed)
  amounts          subtotal, cgst, sgst, igst, total GST, grand total: within Rs 1 (only where ground truth has a value)
  line items       item count equal; share of ground-truth line amounts found within Rs 1
Fields missing from the ground truth are not scored. Dates are compared after parsing common day-first
formats on both sides (1-Nov-25 = 2025-11-01). Numbers written with dots as thousands separators
(17.177.25) are repaired so one bad number does not zero the whole invoice; strict JSON validity is
reported separately. Use --rescore results/<name>_ocr.json to re-score saved answers without the model.

Usage:
    python ocr_eval.py --model <model id> --label <name>
    python compare_ocr.py results/lfm3_ocr.json results/qwen35_ocr.json
"""
import argparse, base64, datetime, difflib, json, os, re, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "ocr_data")
AMOUNTS = ["subtotal", "cgst_amount", "sgst_amount", "igst_amount", "total_gst_amount", "grand_total"]
FIELDS = ["invoice_number", "invoice_date", "vendor_name"] + AMOUNTS + ["item_count", "item_amounts"]

PROMPT = """Extract the data from this invoice (all pages are attached). Reply with JSON only, no other text, in exactly this shape:
{"invoice_number": string, "invoice_date": "YYYY-MM-DD", "vendor_name": string,
 "subtotal": number, "cgst_amount": number, "sgst_amount": number, "igst_amount": number,
 "total_gst_amount": number, "grand_total": number,
 "line_items": [{"description": string, "quantity": number, "unit_rate": number, "amount": number}]}
Rules: vendor_name is the seller who issued the invoice, not the buyer. subtotal is the taxable value before GST.
line item amount is the pre-tax amount of that line. Numbers must be plain numbers without commas or currency
symbols (e.g. 171100.0). Use null for anything not on the invoice."""


def num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.\-]", "", str(v).replace("₹", ""))
    try:
        return float(s) if s not in ("", ".", "-") else None
    except ValueError:
        return None


def norm_id(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower().replace("–", "-"))


def norm_name(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower())
    s = re.sub(r"\b(private|pvt|limited|ltd|llp|co|company|india|the|m s)\b", " ", s)
    return " ".join(s.split())


def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None, False
    body = text[start:end + 1]
    try:
        return json.loads(body), True
    except json.JSONDecodeError:
        pass
    # Repair numbers written with dots as thousands separators (e.g. 17.177.25 -> 17177.25).
    # The value is still compared with the ground truth, so a misread number still counts as wrong.
    fixed = re.sub(r"(?<=[:\s\[,])-?\d+(?:\.\d+){2,}(?=\s*[,}\]])",
                   lambda m: m.group(0).replace(".", "", m.group(0).count(".") - 1), body)
    try:
        return json.loads(fixed), False
    except json.JSONDecodeError:
        return None, False


DATE_FORMATS = ["%Y-%m-%d", "%d-%b-%y", "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d.%m.%Y",
                "%d-%m-%Y", "%d/%m/%y", "%d.%m.%y", "%d-%m-%y", "%b %d, %Y", "%B %d, %Y"]


def to_iso(s):
    """Day-first (Indian) dates in common formats -> YYYY-MM-DD; None if unparseable."""
    s = str(s or "").strip().rstrip(".")
    for f in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def score_case(truth, pred):
    out = {}
    if truth.get("invoice_number"):
        out["invoice_number"] = bool(pred) and norm_id(pred.get("invoice_number")) == norm_id(truth["invoice_number"])
    if truth.get("invoice_date"):
        t = to_iso(truth["invoice_date"]) or str(truth["invoice_date"])
        out["invoice_date"] = bool(pred) and to_iso(pred.get("invoice_date")) == t
    if truth.get("vendor_name"):
        a, b = norm_name(pred.get("vendor_name") if pred else ""), norm_name(truth["vendor_name"])
        out["vendor_name"] = bool(a) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8)
    for k in AMOUNTS:
        t = num(truth.get(k))
        if t is not None:
            p = num(pred.get(k)) if pred else None
            out[k] = p is not None and abs(p - t) <= 1.0
    t_items = truth.get("items") or []
    if t_items:
        p_items = (pred or {}).get("line_items") or []
        p_items = p_items if isinstance(p_items, list) else []
        out["item_count"] = len(p_items) == len(t_items)
        t_amts = [num(i.get("amount")) for i in t_items if num(i.get("amount")) is not None]
        p_amts = [num(i.get("amount")) for i in p_items if isinstance(i, dict) and num(i.get("amount")) is not None]
        if t_amts:
            found, pool = 0, list(p_amts)
            for t in t_amts:
                hit = next((p for p in pool if abs(p - t) <= 1.0), None)
                if hit is not None:
                    found += 1
                    pool.remove(hit)
            out["item_amounts"] = round(found / len(t_amts), 3)   # fraction, not bool
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--max-tokens", type=int, default=2000)
    ap.add_argument("--only", default=None, help="scanned or digital")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--extra", default="{}", help="extra JSON merged into each request")
    ap.add_argument("--timeout", type=int, default=300,
                    help="seconds allowed per invoice; a slower invoice counts as a failure (default 300)")
    ap.add_argument("--rescore", default=None, help="re-score a saved results file instead of calling the model")
    args = ap.parse_args()
    extra = json.loads(args.extra)
    manifest = json.load(open(os.path.join(DATA, "manifest.json")))
    if args.rescore:
        truth = {c["id"]: c["truth"] for c in manifest["cases"]}
        res = json.load(open(args.rescore))
        for x in res["items"]:
            if x.get("raw") is not None:          # answer was not valid JSON last time: try the repair
                x["pred"], x["strict_json"] = parse_json(x["raw"])
                x["valid_json"] = x["pred"] is not None
            else:
                x.setdefault("strict_json", x["valid_json"])
            x["scores"] = score_case(truth[x["id"]], x["pred"])
        json.dump(res, open(args.rescore, "w"), indent=1, ensure_ascii=False)
        return summarize(res, args.rescore)
    cases = [c for c in manifest["cases"] if not args.only or c["kind"] == args.only][:args.limit]
    out = os.path.join(HERE, "results", f"{args.label}_ocr.json")
    res = dict(model=args.model, label=args.label, extra=extra, started=time.strftime("%Y-%m-%d %H:%M:%S"), items=[])

    for c in cases:
        content = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(
            open(os.path.join(DATA, p), "rb").read()).decode()}} for p in c["pages"]]
        content.append({"type": "text", "text": PROMPT})
        body = dict(model=args.model, temperature=0, max_tokens=args.max_tokens,
                    messages=[{"role": "user", "content": content}], **extra)
        t0 = time.perf_counter()
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(
                args.url, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=args.timeout).read())
            text = r["choices"][0]["message"]["content"] or ""
            usage, err = r.get("usage", {}), None
        except Exception as e:
            text, usage, err = "", {}, str(e)
        wall = time.perf_counter() - t0
        if err and re.search(r"Connection refused|Remote end closed|Connection reset", err):
            # The server died (often out of memory on 8 GB Macs). Stop instead of scoring every remaining invoice 0.
            res["aborted"] = f"server stopped responding at {c['id']}: {err}"
            json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)
            print(f"\nSTOPPED: {res['aborted']}\n{len(res['items'])} invoices completed and saved; results are incomplete.")
            return
        pred, strict_json = parse_json(text)
        sc = score_case(c["truth"], pred)
        res["items"].append(dict(id=c["id"], kind=c["kind"], pages=len(c["pages"]), wall_s=round(wall, 1),
                                 valid_json=pred is not None, strict_json=strict_json, scores=sc, pred=pred, raw=text if pred is None else None,
                                 error=err, prompt_tokens=usage.get("prompt_tokens"),
                                 out_tokens=usage.get("completion_tokens")))
        hits = sum(1 for k, v in sc.items() if v is True or (k == "item_amounts" and v == 1))
        flag = "" if pred is not None else ("  [ERROR " + err[:60] + "]" if err else "  [no valid JSON]")
        print(f"  {c['kind']:<8} {hits:>2}/{len(sc):<2} fields  {wall:5.1f}s  {usage.get('prompt_tokens')} tok  "
              f"{c['id'][:55]}{flag}", flush=True)
        json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)

    summarize(res, out)


def summarize(res, out):
    print("\nField accuracy (correct / scored):")
    print(f"  {'field':<18}{'scanned':>12}{'digital':>12}")
    for f in FIELDS:
        row = []
        for kind in ("scanned", "digital"):
            vals = [x["scores"][f] for x in res["items"] if x["kind"] == kind and f in x["scores"]]
            if f == "item_amounts":
                row.append(f"{100 * sum(vals) / len(vals):.0f}%" if vals else "-")
            else:
                row.append(f"{sum(vals)}/{len(vals)}" if vals else "-")
        print(f"  {f:<18}" + "".join(f"{c:>12}" for c in row))
    for kind in ("scanned", "digital"):
        its = [x for x in res["items"] if x["kind"] == kind]
        if its:
            allv = [v for x in its for k, v in x["scores"].items() if k != "item_amounts"]
            print(f"  {kind}: header+count accuracy {100 * sum(allv) / max(len(allv), 1):.1f}%, valid JSON "
                  f"{sum(x['valid_json'] for x in its)}/{len(its)} (strict, no repair needed: {sum(x.get('strict_json', x['valid_json']) for x in its)}), avg {sum(x['wall_s'] for x in its) / len(its):.1f}s per invoice")
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
