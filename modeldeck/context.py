"""Fit a conversation into the model's context window, and add long-term memory to the system prompt.

- The system prompt (plus memory) and the newest messages are always kept; the oldest turns are dropped first.
- Attachments are sent with the latest message only by default; older ones become a short "[earlier image: x]" note,
  so a long chat does not re-send every image on every turn.
- Token counts are estimated from characters, and the estimate is calibrated with the prompt_tokens the server
  reports after each reply.
"""
from .client import content_parts

IMAGE_TOKENS = 1200      # rough cost of one image for small vision models
AUDIO_TOKENS = 600       # rough cost of a short audio clip
DEFAULT_RATIO = 0.30     # tokens per character (about 3.3 characters per token)


def estimate(text: str, ratio: float) -> int:
    return int(len(text or "") * ratio) + 4


def media_cost(atts) -> int:
    return sum(IMAGE_TOKENS if a.get("kind") == "image" else AUDIO_TOKENS for a in atts)


def system_with_memory(system: str, facts, enabled: bool) -> str:
    facts = [f["text"].strip() for f in (facts or []) if f.get("text", "").strip()]
    if not enabled or not facts:
        return system
    block = "Things you know about the user from earlier conversations (use them when relevant, don't recite them):\n"
    block += "\n".join(f"- {f}" for f in facts)
    return (system.strip() + "\n\n" + block) if system.strip() else block


def build_messages(system: str, history: list, budget: int, max_tokens: int, ratio: float = DEFAULT_RATIO,
                   latest_media_only: bool = True):
    """Return (messages, info). info: dropped (older messages left out), est_tokens, text_chars, media_tokens."""
    sys_tokens = estimate(system, ratio) if system else 0
    avail = max(256, budget - max_tokens - sys_tokens)
    picked, used, chars, media, dropped = [], 0, 0, 0, 0
    last = len(history) - 1
    for i in range(last, -1, -1):
        m = history[i]
        atts = m.get("attachments") or []
        send = atts if (i == last or not latest_media_only) else []
        text = m.get("content", "")
        if atts and not send:
            text = "".join(f"[earlier {a['kind']}: {a['name']}]\n" for a in atts) + text
        cost = estimate(text, ratio) + media_cost(send)
        if picked and used + cost > avail:
            dropped = i + 1
            break
        picked.append((m["role"], text, send))
        used += cost
        chars += len(text)
        media += media_cost(send)
    picked.reverse()
    while picked and picked[0][0] == "assistant":      # chat templates expect a user turn first
        picked.pop(0)
        dropped += 1
    msgs = [{"role": "system", "content": system}] if system else []
    msgs += [{"role": r, "content": content_parts(t, a)} for r, t, a in picked]
    return msgs, dict(dropped=dropped, est_tokens=used + sys_tokens, text_chars=chars + len(system or ""),
                      media_tokens=media)


def calibrate(ratio: float, prompt_tokens, text_chars: int, media_tokens: int) -> float:
    """Blend in the real tokens-per-character ratio measured from the server's prompt_tokens."""
    if not prompt_tokens or text_chars < 200:
        return ratio
    measured = (prompt_tokens - media_tokens) / text_chars
    if not 0.1 <= measured <= 0.8:                     # media estimate was off; ignore this sample
        return ratio
    return round(0.6 * ratio + 0.4 * measured, 4)
