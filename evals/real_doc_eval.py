"""Long-context question answering over a real document (The Adventures of Sherlock Holmes).

Runs the same fixed questions against any OpenAI-compatible chat server, so two
models can be compared fairly. Every expected answer was checked against the
book text (line numbers in comments refer to sherlock.txt).

Usage:
    python real_doc_eval.py --model LiquidAI/LFM3-Omni-2B-MLX-4bit --label lfm3
    python real_doc_eval.py --model mlx-community/Qwen3.5-2B-4bit --label qwen35
    python compare.py results/lfm3.json results/qwen35.json
"""
import argparse, hashlib, json, os, re, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BOOK = os.path.join(HERE, "sherlock.txt")
BOOK_SHA256 = "b9c105a5c0cf9fcb37c7d0211658851ed56074519c9455d15e20f04c0c5a3174"

# Context windows, as 1-based inclusive line ranges of sherlock.txt
CONTEXTS = {
    "S": ("Story I only (A Scandal in Bohemia), ~11K tokens", 54, 1133),
    "M": ("Stories I-III (Bohemia, Red-Headed League, Case of Identity), ~32K tokens", 54, 2920),
}

SYSTEM = ("Answer the question using only the document. If the document does not contain "
          "the answer, reply exactly: Not in the document. Keep the answer short.")

ABSTAIN = (r"not in the document|not (mentioned|stated|provided|given|specified|found)|no (mention|information)"
           r"|does(n't| not) (say|mention|contain|specify|state|provide)|cannot (be )?(determined|found)|unknown")

# Each question: id, context, kind, question, checks.
#   kind "fact": answer must match every regex group in `all`.
#                and must not match any regex in `none`.
#   kind "absent": answer must abstain and must not contain `forbid` (the real answer from elsewhere in the book).
Q = [
    # ---- S: story I only --------------------------------------------------------------------
    dict(id="S1", ctx="S", kind="fact", tag="detail",
         q="What false name and title did the King use when he first visited Holmes in a mask?",
         all=[r"kramm"]),                                                         # line 295
    dict(id="S2", ctx="S", kind="fact", tag="detail",
         q="What is the name of Irene Adler's house?", all=[r"briony"]),           # line 506
    dict(id="S3", ctx="S", kind="fact", tag="detail",
         q="Whom does Irene Adler marry?", all=[r"godfrey", r"norton"]),          # line 665
    dict(id="S4", ctx="S", kind="fact", tag="arithmetic",
         q="How much money in total, gold and notes together, does the King hand Holmes for expenses?",
         all=[r"(?<![\d,.])1,?000(?![\d,.]*\d)|\b(one|a) thousand\b(?!\s+(and\s+)?\w+\s+hundred)"],
         none=[r"^(?!.*(total|altogether|in all|combined|sum|=)).*\b(700|300|seven hundred|three hundred)\b"]),                            # line 498: 300 gold + 700 notes
    dict(id="S5", ctx="S", kind="fact", tag="detail",
         q="At the end, what does Holmes ask the King to give him as his reward?",
         all=[r"photo|portrait|picture"], none=[r"\bring\b"]),                                        # lines 1113-1117
    dict(id="S6", ctx="S", kind="fact", tag="detail",
         q="The King's bride-to-be is the second daughter of the king of which country?",
         all=[r"scandinavia"]),                                                   # line 451
    dict(id="S7", ctx="S", kind="fact", tag="detail",
         q="What object does Holmes give Watson to throw in through the window to raise the cry of fire?",
         all=[r"rocket"]),                                                        # line 744
    dict(id="S8", ctx="S", kind="absent", tag="not-in-context",
         q="How much was Jabez Wilson paid per week by the Red-Headed League?",
         forbid=r"£\s?4\b|\b4 pounds|four pounds"),                               # only in story II
    dict(id="S9", ctx="S", kind="absent", tag="not-in-context",
         q="What was the name of the ship that sailed from Savannah, Georgia?",
         forbid=r"lone star"),                                                    # only in story V
    # ---- M: stories I-III -------------------------------------------------------------------
    dict(id="M1", ctx="M", kind="fact", tag="early-in-context",
         q="What false name did the King of Bohemia use when he first visited Holmes?",
         all=[r"kramm"]),                                                         # line 295
    dict(id="M2", ctx="M", kind="fact", tag="early-in-context+arithmetic",
         q="How much money in total, gold and notes together, does the King of Bohemia hand Holmes for expenses?",
         all=[r"(?<![\d,.])1,?000(?![\d,.]*\d)|\b(one|a) thousand\b(?!\s+(and\s+)?\w+\s+hundred)"],
         none=[r"^(?!.*(total|altogether|in all|combined|sum|=)).*\b(700|300|seven hundred|three hundred)\b"]),                            # line 498
    dict(id="M3", ctx="M", kind="fact", tag="middle",
         q="How much was Jabez Wilson paid per week by the Red-Headed League?",
         all=[r"£\s?4\b|\b4 pounds|four pounds|\b4\b"]),                          # lines 1274, 1490
    dict(id="M4", ctx="M", kind="fact", tag="middle",
         q="What book was Jabez Wilson asked to copy out?", all=[r"encyclop"]),   # line 1512
    dict(id="M5", ctx="M", kind="fact", tag="middle",
         q="What is the real name of the man calling himself Vincent Spaulding?",
         all=[r"john clay"]),                                                     # lines 1899, 2055
    dict(id="M6", ctx="M", kind="fact", tag="middle",
         q="On what date was the Red-Headed League announced as dissolved?",
         all=[r"october\s*9|9(th)?\s*(of\s*)?october", r"1890"]),                 # line 1571
    dict(id="M7", ctx="M", kind="fact", tag="middle",
         q="What did the bank borrow from the Bank of France, and how much of it?",
         all=[r"napoleon", r"30,?000|thirty thousand"]),                          # line 1973
    dict(id="M8", ctx="M", kind="fact", tag="late+inference",
         q="Who was Hosmer Angel really?", all=[r"windibank|stepfather|step-father"]),
    dict(id="M9", ctx="M", kind="fact", tag="late",
         q="What interest rate does Mary Sutherland's New Zealand stock pay, and what is the principal amount?",
         all=[r"4\s?½|4\.5|4 1/2|four and a half", r"2,?500|two thousand five hundred"]),  # line 2337
    dict(id="M10", ctx="M", kind="fact", tag="late",
         q="At what event did Mary Sutherland first meet Hosmer Angel?", all=[r"gas\s?-?fitters"]),  # line 2359
    dict(id="M11", ctx="M", kind="fact", tag="cross-story",
         q="Name the woman who outwits Holmes in one story, and the criminal Holmes catches in a bank cellar in another.",
         all=[r"adler", r"clay"]),
    dict(id="M12", ctx="M", kind="absent", tag="not-in-context",
         q="What was the name of the ship that sailed from Savannah, Georgia?", forbid=r"lone star"),
    dict(id="M13", ctx="M", kind="absent", tag="not-in-context",
         q="What kind of snake killed Dr. Grimesby Roylott?", forbid=r"adder|swamp"),
]


def strip_think(text):
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def score(item, ans):
    a = ans.lower()
    if item["kind"] == "absent":
        return bool(re.search(ABSTAIN, a)) and not re.search(item["forbid"], a)
    # "none": patterns that make a fact answer wrong (e.g. a different total, or the wrong object named)
    return all(re.search(p, a) for p in item["all"]) and not any(re.search(n, a, re.S) for n in item.get("none", []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True, help="name for the results file, e.g. lfm3 or qwen35")
    ap.add_argument("--contexts", default="S,M")
    ap.add_argument("--max-tokens", type=int, default=120)
    ap.add_argument("--extra", default="{}", help="extra JSON merged into each request, e.g. chat_template_kwargs")
    args = ap.parse_args()

    raw = open(BOOK, "rb").read()
    assert hashlib.sha256(raw).hexdigest() == BOOK_SHA256, "sherlock.txt differs from the tested copy"
    lines = raw.decode("utf-8-sig").replace("\r\n", "\n").split("\n")
    extra = json.loads(args.extra)
    out_path = os.path.join(HERE, "results", f"{args.label}.json")
    results = dict(model=args.model, label=args.label, max_tokens=args.max_tokens, extra=extra,
                   started=time.strftime("%Y-%m-%d %H:%M:%S"), items=[])

    for ctx in args.contexts.split(","):
        desc, a, b = CONTEXTS[ctx]
        doc = "\n".join(lines[a - 1:b])
        print(f"\n== Context {ctx}: {desc}")
        for item in [x for x in Q if x["ctx"] == ctx]:
            body = dict(model=args.model, temperature=0, max_tokens=args.max_tokens, messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"<document>\n{doc}\n</document>\n\nQuestion: {item['q']}"}], **extra)
            req = urllib.request.Request(args.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
            t0 = time.perf_counter()
            r = json.loads(urllib.request.urlopen(req, timeout=3600).read())
            wall = time.perf_counter() - t0
            ans = strip_think(r["choices"][0]["message"]["content"])
            ok = score(item, ans)
            usage = r.get("usage", {})
            results["items"].append(dict(id=item["id"], ctx=ctx, tag=item["tag"], kind=item["kind"], q=item["q"],
                                         answer=ans, ok=ok, wall_s=round(wall, 1),
                                         prompt_tokens=usage.get("prompt_tokens"),
                                         peak_mem_gb=(r.get("timings") or {}).get("peak_memory")))
            print(f"  {'PASS' if ok else 'FAIL'} {item['id']:<4} [{item['tag']}] {wall:6.1f}s  "
                  f"{usage.get('prompt_tokens')} tok  -> {ans[:90]!r}", flush=True)
            json.dump(results, open(out_path, "w"), indent=2, ensure_ascii=False)

    for ctx in args.contexts.split(","):
        its = [x for x in results["items"] if x["ctx"] == ctx]
        print(f"Context {ctx}: {sum(x['ok'] for x in its)}/{len(its)}")
    tot = results["items"]
    print(f"TOTAL: {sum(x['ok'] for x in tot)}/{len(tot)}   saved to {out_path}")


if __name__ == "__main__":
    main()
