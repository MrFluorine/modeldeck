"""Unit checks for context trimming and memory injection (no model needed): python tests/test_context.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modeldeck import context   # noqa: E402

img = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
img.write(b"\x89PNG fake")
img.close()
ok = []


def check(name, cond, detail=""):
    ok.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'}  {name}  {detail}")


hist = []
for i in range(10):
    hist.append({"role": "user", "content": f"question {i} " + "x" * 400,
                 "attachments": [{"kind": "image", "name": f"pic{i}.png", "path": img.name}] if i in (2, 9) else []})
    hist.append({"role": "assistant", "content": f"answer {i} " + "y" * 400})
hist.append({"role": "user", "content": "latest question", "attachments": [{"kind": "image", "name": "now.png", "path": img.name}]})

msgs, info = context.build_messages("SYS", hist, budget=100000, max_tokens=512)
check("big budget keeps everything", info["dropped"] == 0 and len(msgs) == 1 + len(hist), f"{len(msgs)} messages")
parts = msgs[-1]["content"]
check("newest message carries its image", isinstance(parts, list) and parts[0]["type"] == "image_url")
old = [m for m in msgs if isinstance(m["content"], str) and "[earlier image: pic2.png]" in m["content"]]
check("older images become a short note", len(old) == 1)

msgs, info = context.build_messages("SYS", hist, budget=2500, max_tokens=512)
check("small budget drops oldest turns", info["dropped"] > 0 and msgs[-1]["role"] == "user", f"dropped {info['dropped']}")
check("system prompt always first", msgs[0] == {"role": "system", "content": "SYS"})
check("first kept turn is a user turn", msgs[1]["role"] == "user")
check("estimate stays within budget", info["est_tokens"] <= 2500 - 512, f"~{info['est_tokens']} tokens")

msgs, info = context.build_messages("SYS", hist, budget=600, max_tokens=512)
check("tiny budget still sends the newest message", msgs[-1]["role"] == "user" and len(msgs) >= 2)

s = context.system_with_memory("Be nice.", [{"text": "Favourite colour is teal"}], True)
check("memory added to system prompt", "Favourite colour is teal" in s and s.startswith("Be nice."))
check("memory off -> unchanged", context.system_with_memory("Be nice.", [{"text": "x"}], False) == "Be nice.")
check("calibration moves toward measured ratio", 0.30 < context.calibrate(0.30, 3000, 6000, 0) < 0.5)
check("calibration ignores tiny prompts", context.calibrate(0.30, 50, 100, 0) == 0.30)
os.unlink(img.name)
print(f"\n{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
