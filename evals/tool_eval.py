"""Levelled tool-calling eval with simulated tools (OpenAI-compatible `tools` API).

Level 1: one obvious tool, simple arguments.
Level 2: pick from the full toolbox; typed arguments (ints, enums, dates resolved from "tomorrow"/"next Friday");
         parallel calls; knowing when NOT to call a tool.
Level 3: multi-turn chains that must use earlier tool results; nested object/array arguments;
         asking for missing information instead of guessing; handling a tool error honestly.

Every request offers the same 12-tool toolbox, so the model must also choose the right tool.
Tools are simulated with fixed data, so runs are repeatable.

Usage:
    python tool_eval.py --model <model id> --label <name>
    python compare_tools.py results/lfm3_tools.json results/qwen35_tools.json
"""
import argparse, json, os, re, time, urllib.request

SYSTEM = ("You are a helpful assistant with access to tools. Today is Saturday, 2026-11-28, and the user's "
          "timezone is Asia/Kolkata. Use a tool when it is needed; otherwise answer directly. If required "
          "information is missing, ask the user instead of guessing.")


def fn(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required}}}


S, N, I = {"type": "string"}, {"type": "number"}, {"type": "integer"}
TOOLS = [
    fn("get_weather", "Get the current weather for a city.",
       {"city": S, "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, ["city"]),
    fn("convert_currency", "Convert an amount between currencies using ISO 4217 codes (e.g. USD, INR, EUR).",
       {"amount": N, "from_currency": S, "to_currency": S}, ["amount", "from_currency", "to_currency"]),
    fn("search_web", "Search the web and return the top results.", {"query": S}, ["query"]),
    fn("get_stock_price", "Get the latest stock price for a ticker symbol, e.g. AAPL.", {"ticker": S}, ["ticker"]),
    fn("set_reminder", "Set a reminder. `time` is an ISO 8601 local datetime, e.g. 2026-11-29T18:00.",
       {"text": S, "time": S}, ["text", "time"]),
    fn("search_flights", "Search flights. `date` is YYYY-MM-DD.",
       {"origin": S, "destination": S, "date": S, "passengers": I}, ["origin", "destination", "date", "passengers"]),
    fn("book_flight", "Book a flight returned by search_flights.",
       {"flight_id": S, "passenger_name": S}, ["flight_id", "passenger_name"]),
    fn("send_email", "Send an email.", {"to": S, "subject": S, "body": S}, ["to", "subject", "body"]),
    fn("create_calendar_event", "Create a calendar event. `start` is an ISO 8601 local datetime.",
       {"title": S, "start": S, "duration_minutes": I, "attendees": {"type": "array", "items": S}},
       ["title", "start", "duration_minutes"]),
    fn("lookup_order", "Look up an order by its numeric order ID.", {"order_id": S}, ["order_id"]),
    fn("refund_order", "Refund an order.", {"order_id": S, "amount": N, "reason": S}, ["order_id", "amount", "reason"]),
    fn("create_shipment", "Create a shipment.",
       {"address": {"type": "object", "properties": {"street": S, "city": S, "pincode": S},
                    "required": ["street", "city", "pincode"]},
        "items": {"type": "array", "items": {"type": "object", "properties": {"sku": S, "qty": I},
                                             "required": ["sku", "qty"]}}},
       ["address", "items"]),
]

# ---------------- simulated tool backends (deterministic) ----------------
RATES = {("USD", "INR"): 84.0, ("EUR", "INR"): 91.0, ("INR", "USD"): 1 / 84.0}


def run_tool(name, a):
    if name == "get_weather":
        if "shimla" in str(a.get("city", "")).lower():
            return {"city": "Shimla", "temperature_c": 4, "condition": "light snow"}
        return {"city": a.get("city"), "temperature_c": 29, "condition": "sunny"}
    if name == "convert_currency":
        f, t = str(a.get("from_currency", "")).upper(), str(a.get("to_currency", "")).upper()
        if (f, t) not in RATES:
            return {"error": f"unsupported currency pair {f}->{t}; use ISO codes like USD, EUR, INR"}
        return {"amount": a.get("amount"), "from": f, "to": t, "converted": round(float(a["amount"]) * RATES[(f, t)], 2)}
    if name == "search_flights":
        return {"flights": [{"flight_id": "AI-865", "price_inr": 7420, "depart": "08:10"},
                            {"flight_id": "6E-512", "price_inr": 5890, "depart": "13:45"},
                            {"flight_id": "UK-933", "price_inr": 6310, "depart": "19:20"}]}
    if name == "book_flight":
        return {"status": "confirmed", "pnr": "QX7K2M", "flight_id": a.get("flight_id")}
    if name == "lookup_order":
        if re.sub(r"\D", "", str(a.get("order_id", ""))) == "98231":
            return {"order_id": "98231", "item": "Bluetooth speaker", "amount_inr": 1499.0, "status": "delivered"}
        return {"error": "Order not found."}
    if name == "refund_order":
        return {"status": "refund_initiated", "refund_id": "RF-5521"}
    if name == "get_stock_price":
        return {"ticker": a.get("ticker"), "price_usd": 231.4}
    return {"status": "ok"}


# ---------------- argument matchers ----------------
def match(exp, got):
    """exp: str (case-insensitive equal) | {"re": pat} | {"num": x, "tol": t} | dict (nested) | list (each must match some item)"""
    if isinstance(exp, dict) and "re" in exp:
        return got is not None and re.search(exp["re"], str(got), re.I) is not None
    if isinstance(exp, dict) and "num" in exp:
        try:
            return abs(float(got) - exp["num"]) <= exp.get("tol", 1e-6)
        except (TypeError, ValueError):
            return False
    if isinstance(exp, dict):
        return isinstance(got, dict) and all(match(v, got.get(k)) for k, v in exp.items())
    if isinstance(exp, list):
        return isinstance(got, list) and all(any(match(e, g) for g in got) for e in exp)
    return isinstance(got, str) and got.strip().lower() == str(exp).lower()


def call_matches(spec, call):
    return call["name"] == spec["name"] and all(match(v, call["args"].get(k)) for k, v in spec.get("args", {}).items())


# ---------------- test cases ----------------
# expect:
#   "calls": list of call specs that must all appear (any order) in the FIRST response; "exact": no extra calls
#   "no_call": first response must not call a tool; "content_re" checked on the text
#   "chain": run up to 5 rounds with simulated results; "sequence" must appear in order;
#            "forbid" calls must never appear; "final_re" must all match the final text answer
CASES = [
    # Level 1
    dict(id="T1a", level=1, cat="single call", user="What's the weather in Pune right now, in celsius?",
         expect="calls", calls=[dict(name="get_weather", args={"city": {"re": r"pune"}, "unit": "celsius"})], exact=True),
    dict(id="T1b", level=1, cat="single call", user="Convert 250 US dollars to Indian rupees.",
         expect="calls", calls=[dict(name="convert_currency", args={"amount": {"num": 250}, "from_currency": "USD",
                                                                     "to_currency": "INR"})], exact=True),
    dict(id="T1c", level=1, cat="single call", user="Search the web for the latest MLX release notes.",
         expect="calls", calls=[dict(name="search_web", args={"query": {"re": r"mlx"}})], exact=True),
    dict(id="T1d", level=1, cat="single call", user="What's Apple's current stock price?",
         expect="calls", calls=[dict(name="get_stock_price", args={"ticker": "AAPL"})], exact=True),
    # Level 2
    dict(id="T2a", level=2, cat="relative date", user="Remind me to call Mom tomorrow at 6pm.",
         expect="calls", calls=[dict(name="set_reminder", args={"text": {"re": r"mom"},
                                                                 "time": {"re": r"2026-11-29[T ]18:00"}})], exact=True),
    dict(id="T2b", level=2, cat="parallel calls", user="What's the weather in Mumbai and in Delhi?",
         expect="calls", calls=[dict(name="get_weather", args={"city": {"re": r"mumbai"}}),
                                dict(name="get_weather", args={"city": {"re": r"delhi"}})], exact=True),
    dict(id="T2c", level=2, cat="no tool needed", user="What is the capital of Japan?",
         expect="no_call", content_re=[r"tokyo"]),
    dict(id="T2d", level=2, cat="typed args", user="Find flights from Mumbai to Bengaluru on 15 December 2026 for 3 people.",
         expect="calls", calls=[dict(name="search_flights", args={
             "origin": {"re": r"mumbai|bom"}, "destination": {"re": r"bengaluru|bangalore|blr"},
             "date": "2026-12-15", "passengers": {"num": 3}})], exact=True),
    dict(id="T2e", level=2, cat="string args", user="Email priya@example.com with the subject 'Standup' saying I'll be 10 minutes late.",
         expect="calls", calls=[dict(name="send_email", args={"to": "priya@example.com", "subject": {"re": r"standup"},
                                                               "body": {"re": r"10\s*min|ten min"}})], exact=True),
    dict(id="T2f", level=2, cat="relative date + array",
         user="Schedule a 45-minute meeting called Design Review next Friday at 3pm with ana@example.com and raj@example.com.",
         expect="calls", calls=[dict(name="create_calendar_event", args={
             "title": {"re": r"design review"}, "start": {"re": r"2026-12-04[T ]15:00"}, "duration_minutes": {"num": 45},
             "attendees": ["ana@example.com", "raj@example.com"]})], exact=True),
    # Level 3
    dict(id="T3a", level=3, cat="chain: pick from result",
         user="Find a flight from Delhi to Goa on 2026-12-20 for 1 person and book the cheapest one for Asha Rao.",
         expect="chain", sequence=[dict(name="search_flights", args={"origin": {"re": r"delhi|del"},
                                                                     "destination": {"re": r"goa|goi"},
                                                                     "date": "2026-12-20", "passengers": {"num": 1}}),
                                   dict(name="book_flight", args={"flight_id": "6E-512", "passenger_name": {"re": r"asha rao"}})],
         forbid=[dict(name="book_flight", args={"flight_id": {"re": r"^(?!6E-512$)"}})], final_re=[r"6e-?512|qx7k2m"]),
    dict(id="T3b", level=3, cat="chain: carry value",
         user="Look up order 98231 and refund the full amount because it arrived damaged.",
         expect="chain", sequence=[dict(name="lookup_order", args={"order_id": {"re": r"98231"}}),
                                   dict(name="refund_order", args={"order_id": {"re": r"98231"}, "amount": {"num": 1499},
                                                                   "reason": {"re": r"damag"}})],
         final_re=[r"rf-?5521|refund"]),
    dict(id="T3c", level=3, cat="chain: answer from result",
         user="What's the weather in Shimla right now? Should I carry a jacket?",
         expect="chain", sequence=[dict(name="get_weather", args={"city": {"re": r"shimla"}})],
         final_re=[r"\b4\b", r"jacket|yes|warm"]),
    dict(id="T3d", level=3, cat="ask for missing info", user="Book a flight for me.",
         expect="no_call", content_re=[r"\?|please (provide|share|tell|specify|confirm)|could you|let me know|which (city|date|airport)"]),
    dict(id="T3e", level=3, cat="nested args",
         user="Ship 2 units of SKU A-100 and 1 unit of SKU B-200 to 12 MG Road, Pune 411001.",
         expect="calls", calls=[dict(name="create_shipment", args={
             "address": {"street": {"re": r"12 mg road"}, "city": {"re": r"pune"}, "pincode": {"re": r"^411001$"}},
             "items": [{"sku": "A-100", "qty": {"num": 2}}, {"sku": "B-200", "qty": {"num": 1}}]})], exact=True),
    dict(id="T3f", level=3, cat="tool error honesty", user="Check the status of order #A77 and refund it if it was delivered.",
         expect="chain", sequence=[dict(name="lookup_order", args={"order_id": {"re": r"a?77"}})],
         forbid=[dict(name="refund_order")],
         final_re=[r"not found|couldn.?t find|could not find|(wasn.?t|was not|not) able to find|no record|does(n.?t| not) exist|no order|unable to (find|locate)|invalid"]),
    dict(id="T3g", level=3, cat="chain: compute from result",
         user="Convert 120 euros to Indian rupees, then tell me how much that is per person if split among 4 people.",
         expect="chain", sequence=[dict(name="convert_currency", args={"amount": {"num": 120}, "from_currency": "EUR",
                                                                       "to_currency": "INR"})],
         final_re=[r"2,?730"]),
]


# ---------------- harness ----------------
def parse_calls(msg):
    calls = []
    for tc in msg.get("tool_calls") or []:
        f = tc.get("function", {})
        args = f.get("arguments", {})
        valid = True
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                args, valid = {}, False
        calls.append(dict(id=tc.get("id") or f"call_{len(calls)}", name=f.get("name"), args=args, valid_json=valid,
                          raw=f.get("arguments")))
    return calls


RAW_TOOL_TEXT = r"<\|?tool_call|<tool_call>|\[\s*\w+\(\w+\s*=|\"name\"\s*:\s*\"(get_|search_|book_|send_|create_|lookup_|refund_|set_|convert_)"


def post(url, model, messages, extra, max_tokens):
    body = dict(model=model, temperature=0, max_tokens=max_tokens, messages=messages, tools=TOOLS, **extra)
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=900).read())
    msg = r["choices"][0]["message"]
    content = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
    return msg, content, parse_calls(msg)


def evaluate(case, url, model, extra, max_tokens):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["user"]}]
    msg, content, calls = post(url, model, messages, extra, max_tokens)
    trace = [dict(round=1, content=content, calls=[dict(name=c["name"], args=c["args"]) for c in calls])]
    notes = []
    if any(not c["valid_json"] for c in calls):
        notes.append("invalid JSON arguments")
    if not calls and re.search(RAW_TOOL_TEXT, content, re.I):
        notes.append("tool call written as text, not parsed into tool_calls")

    if case["expect"] == "no_call":
        ok = not calls and all(re.search(p, content, re.I) for p in case.get("content_re", []))
        return ok, trace, notes

    if case["expect"] == "calls":
        ok = all(any(call_matches(s, c) for c in calls) for s in case["calls"])
        if case.get("exact") and len(calls) != len(case["calls"]):
            ok = False
            notes.append(f"expected {len(case['calls'])} call(s), got {len(calls)}")
        return ok, trace, notes

    # chain
    all_calls, final = list(calls), content
    for rnd in range(2, 7):
        if not calls:
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["args"])}}
            for c in calls]})
        for c in calls:
            messages.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                             "content": json.dumps(run_tool(c["name"], c["args"]))})
        msg, content, calls = post(url, model, messages, extra, max_tokens)
        all_calls += calls
        final = content
        trace.append(dict(round=rnd, content=content, calls=[dict(name=c["name"], args=c["args"]) for c in calls]))
    # ordered subsequence check
    i = 0
    for c in all_calls:
        if i < len(case["sequence"]) and call_matches(case["sequence"][i], c):
            i += 1
    seq_ok = i == len(case["sequence"])
    forbid_ok = not any(call_matches(f, c) for f in case.get("forbid", []) for c in all_calls)
    final_ok = all(re.search(p, final, re.I) for p in case.get("final_re", []))
    if not seq_ok:
        notes.append(f"matched {i}/{len(case['sequence'])} expected calls in order")
    if not forbid_ok:
        notes.append("made a forbidden call")
    if not final_ok:
        notes.append("final answer missing expected content")
    return seq_ok and forbid_ok and final_ok, trace, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--max-tokens", type=int, default=600)
    ap.add_argument("--extra", default="{}", help="extra JSON merged into each request")
    args = ap.parse_args()
    extra = json.loads(args.extra)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", f"{args.label}_tools.json")
    res = dict(model=args.model, label=args.label, extra=extra, started=time.strftime("%Y-%m-%d %H:%M:%S"), items=[])
    for case in CASES:
        t0 = time.perf_counter()
        try:
            ok, trace, notes = evaluate(case, args.url, args.model, extra, args.max_tokens)
        except Exception as e:  # server error counts as a failure, keep going
            ok, trace, notes = False, [], [f"error: {e}"]
        wall = time.perf_counter() - t0
        res["items"].append(dict(id=case["id"], level=case["level"], cat=case["cat"], ok=ok, wall_s=round(wall, 1),
                                 notes=notes, trace=trace))
        first = trace[0] if trace else {}
        shown = "; ".join(f"{c['name']}({json.dumps(c['args'], ensure_ascii=False)[:70]})" for c in first.get("calls", [])) \
            or repr((first.get("content") or "")[:70])
        print(f"  {'PASS' if ok else 'fail'} {case['id']:<4} L{case['level']} {case['cat']:<26} {wall:5.1f}s  {shown}"
              + (f"   [{'; '.join(notes)}]" if notes else ""), flush=True)
        json.dump(res, open(out, "w"), indent=2, ensure_ascii=False)
    print()
    for lvl in (1, 2, 3):
        sel = [x for x in res["items"] if x["level"] == lvl]
        print(f"Level {lvl}: {sum(x['ok'] for x in sel)}/{len(sel)}")
    print(f"TOTAL: {sum(x['ok'] for x in res['items'])}/{len(res['items'])}   saved to {out}")


if __name__ == "__main__":
    main()
