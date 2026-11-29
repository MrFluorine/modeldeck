"""Build the invoice OCR test set: render invoice PDFs to page images and collect ground truth.

Selects every scanned invoice (PDF with no text layer) plus an equal-sized, fixed random sample of
digital invoices. Both are rendered to images, so the model always reads pixels, never a text layer.
Needs PyMuPDF (pip install pymupdf); the eval itself does not.

Usage: python prepare_ocr.py /path/to/invoice-extraction [--dpi 150] [--max-pages 3]
Writes ocr_data/manifest.json and ocr_data/<case id>/page<N>.jpg
"""
import argparse, glob, json, os, random, re
import pymupdf

SETS = ["train_50", "valid_50", "valid_72", "test_60", "test_116"]
HERE = os.path.dirname(os.path.abspath(__file__))


def gt_dir(root, s, folder):
    return os.path.join(root, s, folder) if s in ("train_50", "valid_50", "valid_72") \
        else os.path.join(root, "test_176_GT_jsons", folder)


def load_gt(path):
    d = json.load(open(path))
    inv = d["invoices"][0] if "invoices" in d else d
    items = []
    for it in (inv.get("materialItems") or []) + (inv.get("serviceItems") or []):
        amt = it.get("taxableAmount") if it.get("taxableAmount") is not None else it.get("totalAmount")
        items.append(dict(description=it.get("description"), amount=amt,
                          quantity=it.get("quantityBilled", it.get("quantity")), unit_rate=it.get("unitRate")))
    return dict(invoice_number=inv.get("invoiceNumber"), invoice_date=inv.get("invoiceDate"),
                vendor_name=(inv.get("vendor") or {}).get("name"), subtotal=inv.get("subtotal"),
                cgst_amount=inv.get("cgstAmount"), sgst_amount=inv.get("sgstAmount"), igst_amount=inv.get("igstAmount"),
                total_gst_amount=inv.get("totalGstAmount"), grand_total=inv.get("grandTotal"),
                invoice_type=inv.get("invoiceType"), items=items)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--max-pages", type=int, default=3)
    ap.add_argument("--digital", type=int, default=None, help="digital invoices to sample (default: same as scanned)")
    args = ap.parse_args()

    scanned, digital = [], []
    for s in SETS:
        for folder in sorted(os.listdir(os.path.join(args.root, s))):
            fd = os.path.join(args.root, s, folder)
            pdfs, gts = glob.glob(os.path.join(fd, "*.pdf")), glob.glob(os.path.join(gt_dir(args.root, s, folder), "GT_*.json"))
            if not os.path.isdir(fd) or not pdfs or not gts:
                continue
            doc = pymupdf.open(pdfs[0])
            entry = (s, folder, pdfs[0], gts[0])
            (scanned if sum(len(p.get_text().strip()) for p in doc) < 50 else digital).append(entry)

    n_digital = len(scanned) if args.digital is None else args.digital
    chosen = [("scanned", e) for e in scanned] + [("digital", e) for e in random.Random(0).sample(digital, n_digital)]

    out_dir = os.path.join(HERE, "ocr_data")
    os.makedirs(out_dir, exist_ok=True)
    manifest = dict(dpi=args.dpi, max_pages=args.max_pages, cases=[])
    for kind, (s, folder, pdf, gt) in chosen:
        cid = re.sub(r"[^A-Za-z0-9]+", "_", f"{s}_{folder}")[:80].strip("_")
        os.makedirs(os.path.join(out_dir, cid), exist_ok=True)
        doc = pymupdf.open(pdf)
        pages = []
        for i, page in enumerate(doc):
            if i >= args.max_pages:
                break
            rel = f"{cid}/page{i + 1}.jpg"
            page.get_pixmap(dpi=args.dpi).save(os.path.join(out_dir, rel), jpg_quality=90)
            pages.append(rel)
        manifest["cases"].append(dict(id=cid, kind=kind, set=s, folder=folder, total_pages=doc.page_count,
                                      pages=pages, truth=load_gt(gt)))
        print(f"{kind:<8} {len(pages)}/{doc.page_count} pages  {cid}")
    json.dump(manifest, open(os.path.join(out_dir, "manifest.json"), "w"), indent=1, ensure_ascii=False)
    print(f"\n{len(manifest['cases'])} cases written to {out_dir}")


if __name__ == "__main__":
    main()
