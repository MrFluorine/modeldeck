"""Levelled reasoning eval: Maths, Physics, Chemistry, Philosophy, Logic & puzzles.

Levels: 1 = school basics, 2 = senior school / multi-step, 3 = undergraduate / tricky.
Answer types are scored automatically:
  num  -> first number on the ANSWER line, within a relative tolerance (fractions like 3/8 accepted)
  mc   -> multiple-choice letter
  text -> regex on the ANSWER line
Numeric answers were computed independently with Python before being written here.

Usage:
    python reasoning_eval.py --model <model id> --label <name> [--modes direct,steps]
    python compare_reasoning.py results/lfm3_reasoning.json results/qwen35_reasoning.json
"""
import argparse, json, os, re, time, urllib.request

# (id, subject, level, type, question, expected, tolerance-or-None)
Q = [
    # ------------------------------ Maths ------------------------------
    ("MA1a", "Maths", 1, "num", "What is 15% of 240?", 36, 0.001),
    ("MA1b", "Maths", 1, "num", "Solve for x: 3x + 7 = 25.", 6, 0.001),
    ("MA1c", "Maths", 1, "num", "Using pi = 22/7, what is the area in cm^2 of a circle of radius 7 cm?", 154, 0.001),
    ("MA2a", "Maths", 2, "num", "How many distinct arrangements are there of the letters in the word LEVEL?", 30, 0.001),
    ("MA2b", "Maths", 2, "num", "A fair coin is tossed 4 times. What is the probability of exactly 2 heads? Give a decimal.", 0.375, 0.001),
    ("MA2c", "Maths", 2, "num", "What is the derivative of f(x) = x^3 * ln(x) evaluated at x = 1?", 1, 0.001),
    ("MA2d", "Maths", 2, "num", "What is the sum of all prime numbers less than 30?", 129, 0.001),
    ("MA3a", "Maths", 3, "num", "How many trailing zeros does 100! (100 factorial) have?", 24, 0.001),
    ("MA3b", "Maths", 3, "num", "Evaluate the definite integral of x * e^x from x = 0 to x = 1.", 1, 0.001),
    ("MA3c", "Maths", 3, "num", "What is the remainder when 2^2026 is divided by 7?", 2, 0.001),
    ("MA3d", "Maths", 3, "num", "How many positive divisors does 360 have?", 24, 0.001),
    ("MA3e", "Maths", 3, "num", "What is the largest eigenvalue of the matrix [[2, 1], [1, 2]]?", 3, 0.001),
    # ------------------------------ Physics ----------------------------
    ("PH1a", "Physics", 1, "num", "A car travels 150 km in 2.5 hours. What is its average speed in km/h?", 60, 0.001),
    ("PH1b", "Physics", 1, "num", "What net force in newtons accelerates a 5 kg mass at 3 m/s^2?", 15, 0.001),
    ("PH1c", "Physics", 1, "num", "A 12 V battery drives a current of 3 A through a resistor. What is the resistance in ohms?", 4, 0.001),
    ("PH2a", "Physics", 2, "num", "A ball is dropped from rest from a height of 45 m. Taking g = 10 m/s^2 and ignoring air resistance, how many seconds until it hits the ground?", 3, 0.001),
    ("PH2b", "Physics", 2, "num", "What is the equivalent resistance in ohms of a 6 ohm and a 3 ohm resistor connected in parallel?", 2, 0.001),
    ("PH2c", "Physics", 2, "num", "A projectile is launched at 20 m/s at 30 degrees above the horizontal. With g = 10 m/s^2, what is its maximum height in metres?", 5, 0.01),
    ("PH3a", "Physics", 3, "num", "What is the period in seconds of a simple pendulum of length 1 m where g = 9.8 m/s^2?", 2.007, 0.01),
    ("PH3b", "Physics", 3, "num", "Using hc = 1240 eV*nm, what is the energy in eV of a photon of wavelength 500 nm?", 2.48, 0.01),
    ("PH3c", "Physics", 3, "num", "A 0.5 kg mass hangs on a spring with k = 200 N/m. What is the angular frequency of oscillation in rad/s?", 20, 0.01),
    ("PH3d", "Physics", 3, "num", "A spaceship moves at 0.6c relative to Earth. A clock on the ship measures 10 s between two ticks. How many seconds pass between those ticks as measured on Earth?", 12.5, 0.01),
    ("PH3e", "Physics", 3, "num", "How many joules are stored in a 10 microfarad capacitor charged to 100 V?", 0.05, 0.01),
    # ------------------------------ Chemistry --------------------------
    ("CH1a", "Chemistry", 1, "num", "How many protons are in the nucleus of a carbon atom?", 6, 0.001),
    ("CH1b", "Chemistry", 1, "text", "What is the chemical formula of common table salt?", r"\bnacl\b", None),
    ("CH1c", "Chemistry", 1, "num", "What is the pH of pure water at 25 degrees C?", 7, 0.001),
    ("CH2a", "Chemistry", 2, "num", "Using H = 1, S = 32 and O = 16, what is the molar mass of H2SO4 in g/mol?", 98, 0.001),
    ("CH2b", "Chemistry", 2, "num", "How many moles of water are in 36 g of water (H = 1, O = 16)?", 2, 0.001),
    ("CH2c", "Chemistry", 2, "num", "What is the pH of a 0.001 M HCl solution?", 3, 0.001),
    ("CH2d", "Chemistry", 2, "num", "Balance C3H8 + O2 -> CO2 + H2O with the smallest whole numbers. What is the coefficient of O2?", 5, 0.001),
    ("CH3a", "Chemistry", 3, "num", "A radioactive isotope has a half-life of 5 years. What fraction of a sample remains after 20 years? Give a decimal.", 0.0625, 0.001),
    ("CH3b", "Chemistry", 3, "num", "What volume in litres does 1 mol of ideal gas occupy at 300 K and 1 atm, using R = 0.0821 L*atm/(mol*K)?", 24.63, 0.01),
    ("CH3c", "Chemistry", 3, "num", "What is the oxidation state of manganese in KMnO4?", 7, 0.001),
    ("CH3d", "Chemistry", 3, "text", "What is the hybridisation of each carbon atom in ethyne (C2H2)?", r"\bsp\b(?!\s*[23\^])", None),
    ("CH3e", "Chemistry", 3, "num", "What is the pH of a 0.1 M acetic acid solution, given Ka = 1.8e-5? Give two decimal places.", 2.87, 0.02),
    # ------------------------------ Philosophy -------------------------
    ("PL1a", "Philosophy", 1, "mc", "Who wrote 'The Republic'? A) Aristotle B) Plato C) Socrates D) Kant", "B", None),
    ("PL1b", "Philosophy", 1, "mc", "'Cogito, ergo sum' is associated with which philosopher? A) Descartes B) Hume C) Locke D) Nietzsche", "A", None),
    ("PL1c", "Philosophy", 1, "mc", "Which ethical theory judges actions solely by their outcomes? A) Deontology B) Virtue ethics C) Consequentialism D) Existentialism", "C", None),
    ("PL2a", "Philosophy", 2, "text", "Is this argument logically valid? 'All philosophers are thinkers. Socrates is a thinker. Therefore Socrates is a philosopher.' Answer yes or no.", r"^\W*no\b|not valid|invalid", None),
    ("PL2b", "Philosophy", 2, "mc", "Which fallacy is this: 'You can't trust his argument about climate because he is a rude person.' A) Straw man B) Ad hominem C) Slippery slope D) False dilemma", "B", None),
    ("PL2c", "Philosophy", 2, "mc", "Which formulation of Kant's categorical imperative says to treat humanity never merely as a means? A) Universal Law B) Humanity C) Autonomy D) Kingdom of Ends", "B", None),
    ("PL2d", "Philosophy", 2, "mc", "'If P then Q. Not Q.' What follows? A) P B) Q C) Not P D) Nothing follows", "C", None),
    ("PL3a", "Philosophy", 3, "mc", "Gettier cases are counterexamples to which account of knowledge? A) Knowledge as justified true belief B) Knowledge as innate ideas C) Knowledge as sense data D) Knowledge as social consensus", "A", None),
    ("PL3b", "Philosophy", 3, "mc", "Hume's problem of induction concerns: A) justifying inferences from observed to unobserved cases B) how mind and body interact C) proofs of God's existence D) whether free will exists", "A", None),
    ("PL3c", "Philosophy", 3, "text", "Is this argument valid? 'Either A or B. If A then C. If B then C. Therefore C.' Answer yes or no.", r"^\W*yes\b|^\W*valid", None),
    ("PL3d", "Philosophy", 3, "mc", "'Not everyone who studies passes' is logically equivalent to: A) No one who studies passes B) Someone who studies does not pass C) Everyone who studies fails D) Someone who does not study passes", "B", None),
    ("PL3e", "Philosophy", 3, "mc", "The 'fat man' (footbridge) variant of the trolley problem is mainly used to show a tension between: A) maximising outcomes and the intuition against using a person merely as a means B) free will and determinism C) realism and anti-realism D) rationalism and empiricism", "A", None),
    # ------------------------------ Logic & puzzles --------------------
    ("LG1a", "Logic", 1, "num", "A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How many cents does the ball cost?", (5, 0.05), 0.001),
    ("LG1b", "Logic", 1, "num", "If 5 machines take 5 minutes to make 5 widgets, how many minutes would 100 machines take to make 100 widgets?", 5, 0.001),
    ("LG1c", "Logic", 1, "num", "How many times does the letter 'r' appear in the word 'strawberry'?", 3, 0.001),
    ("LG2a", "Logic", 2, "text", "Ravi is taller than Sita. Sita is taller than Arjun. Meera is shorter than Arjun. Who is the second shortest?", r"arjun", None),
    ("LG2b", "Logic", 2, "text", "28 November 2026 is a Saturday. What day of the week is 25 December 2026?", r"friday", None),
    ("LG2c", "Logic", 2, "num", "What does this Python code print?\nx = 0\nfor i in range(1, 6):\n    if i % 2:\n        x += i * i\n    else:\n        x -= i\nprint(x)", 29, 0.001),
    ("LG3a", "Logic", 3, "text", "Knights always tell the truth and knaves always lie. A says: 'B is a knave.' B says: 'A and I are the same type.' Is A a knight or a knave?", r"^[^k]*knight", None),
    ("LG3b", "Logic", 3, "num", "A tank is filled by pipe A in 6 hours and by pipe B in 4 hours, and a drain empties it in 12 hours. With all three open from empty, how many hours to fill it?", 3, 0.001),
    ("LG3c", "Logic", 3, "num", "Three boxes are labelled 'apples', 'oranges' and 'mixed', and every label is wrong. What is the minimum number of fruits you must draw (from boxes of your choice) to correctly relabel all boxes?", 1, 0.001),
]

MODES = {
    "direct": "Answer the question. Give only the final answer on one line starting with 'ANSWER:'. "
              "For multiple choice give only the letter. For numbers give only the number in the unit asked.",
    "steps": "Think through the problem step by step, then give the final answer on the last line starting with "
             "'ANSWER:'. For multiple choice give only the letter. For numbers give only the number in the unit asked.",
}

NUM = r"[-−]?\d[\d,]*(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?(?:[eE][-+]?\d+)?"


def final_line(text):
    m = re.findall(r"ANSWER\s*[:：]\s*(.+)", text, flags=re.I)
    if m:
        return m[-1].strip()
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1].strip() if lines else ""


def to_number(s):
    s = s.replace("−", "-").replace("$", "").replace("\\", "")
    s = re.sub(r"\\?(frac)\{(\d+)\}\{(\d+)\}", r"\2/\3", s)
    s = re.sub(r"\^\s*[-+]?\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", " ", s)   # drop unit exponents like m^2, cm², s⁻¹
    m = re.findall(NUM, s)
    if not m:
        return None
    tok = m[-1].replace(",", "").replace(" ", "")   # last number on the ANSWER line
    if "/" in tok:
        a, b = tok.split("/")
        return float(a) / float(b) if float(b) else None
    return float(tok)


def score(kind, ans, expected, tol):
    a = ans.lower().replace("*", "").strip()
    if kind == "num":
        v = to_number(a)
        accepted = expected if isinstance(expected, tuple) else (expected,)
        return v is not None and any(abs(v - e) <= tol * max(abs(e), 1e-9) for e in accepted)
    if kind == "mc":
        m = re.search(r"\b([a-d])\b", a)
        return bool(m) and m.group(1).upper() == expected
    return bool(re.search(expected, a))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--modes", default="direct,steps")
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--extra", default="{}", help="extra JSON merged into each request")
    args = ap.parse_args()
    extra = json.loads(args.extra)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", f"{args.label}_reasoning.json")
    res = dict(model=args.model, label=args.label, extra=extra, started=time.strftime("%Y-%m-%d %H:%M:%S"), items=[])

    for mode in args.modes.split(","):
        print(f"\n### mode = {mode}")
        for qid, subj, lvl, kind, q, exp, tol in Q:
            body = dict(model=args.model, temperature=0, max_tokens=args.max_tokens, messages=[
                {"role": "system", "content": MODES[mode]}, {"role": "user", "content": q}], **extra)
            req = urllib.request.Request(args.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
            t0 = time.perf_counter()
            r = json.loads(urllib.request.urlopen(req, timeout=900).read())
            wall = time.perf_counter() - t0
            text = re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"]["content"] or "", flags=re.S).strip()
            ans = final_line(text)
            ok = score(kind, ans, exp, tol)
            res["items"].append(dict(id=qid, mode=mode, subject=subj, level=lvl, ok=ok, answer=ans,
                                     expected=exp, wall_s=round(wall, 1),
                                     out_tokens=r.get("usage", {}).get("completion_tokens"), full=text))
            print(f"  {'PASS' if ok else 'fail'} {qid:<5} L{lvl} {subj:<10} {wall:5.1f}s  -> {ans[:60]!r}  (expected {exp})",
                  flush=True)
            json.dump(res, open(out, "w"), indent=2, ensure_ascii=False)

    print("\nScore by subject and level (passed/total):")
    subjects = ["Maths", "Physics", "Chemistry", "Philosophy", "Logic"]
    for mode in args.modes.split(","):
        its = [x for x in res["items"] if x["mode"] == mode]
        print(f"\n  mode={mode}   " + "   ".join(f"L{l}" for l in (1, 2, 3)) + "   all")
        for s in subjects + ["ALL"]:
            cells = []
            for l in (1, 2, 3, None):
                sel = [x for x in its if (s == "ALL" or x["subject"] == s) and (l is None or x["level"] == l)]
                cells.append(f"{sum(x['ok'] for x in sel)}/{len(sel)}")
            print(f"  {s:<11}" + "  ".join(f"{c:>5}" for c in cells))
    print(f"\nsaved to {out}")


if __name__ == "__main__":
    main()
