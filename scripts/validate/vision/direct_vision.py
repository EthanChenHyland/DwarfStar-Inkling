"""Vision through Inkling's Splash API (127.0.0.1:8230): each fixture's known answer, its token cost (prompt tokens with
the image minus the same question without it), a two-image request and one large image. Greedy, effort high.

    python3 -B scripts/validate/vision/direct_vision.py FIXTURES_DIR OUT.json [LARGE.png]
"""
import base64
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import target  # noqa: E402

URL = target.BASE + "/v1/chat/completions"
QUESTIONS = {
    "text.png": ("What text is written in this image? Reply with the exact text only.", lambda a: "INKLING VISION 482" in a.upper()),
    "shapes.png": ("Describe the shapes: which shape and colour is on the left, which shape and colour is directly above the "
                   "blue square, and how many shapes are there? Answer in one short sentence.",
                   lambda a: "red" in a.lower() and "circle" in a.lower() and "green" in a.lower() and "triangle" in a.lower() and ("3" in a or "three" in a.lower())),
    "code.png": ("What is the value of TIMEOUT_MS in this code, and what is the bug in total()? Answer in one or two sentences.",
                 lambda a: "4500" in a.replace(",", "") and ("+=" in a or "add" in a.lower() or "accumulat" in a.lower() or "overwrit" in a.lower())),
}


def url(path):
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def ask(content, max_tokens=1024):
    body = {"model": target.SERVED, "temperature": 0, "reasoning_effort": "high", "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}]}
    t0 = time.monotonic()
    v = json.load(urllib.request.urlopen(urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=900))
    timings = v.get("timings") or {}
    return {"answer": v["choices"][0]["message"].get("content") or "", "prompt_tokens": v["usage"]["prompt_tokens"],
            "seconds": round(time.monotonic() - t0, 2), "prompt_ms": timings.get("prompt_ms"), "finish": v["choices"][0]["finish_reason"]}


def main(fixtures, out, large=None):
    fixtures = Path(fixtures)
    manifest = json.loads((fixtures / "manifest.json").read_text())
    rows = {}
    for name, (question, check) in QUESTIONS.items():
        text_only = ask([{"type": "text", "text": question}], 64)
        with_image = ask([{"type": "image_url", "image_url": {"url": url(fixtures / name)}}, {"type": "text", "text": question}])
        rows[name] = {**with_image, "correct": bool(check(with_image["answer"])), "image_tokens": with_image["prompt_tokens"] - text_only["prompt_tokens"],
                      "pixels": manifest[name]["width"] * manifest[name]["height"]}
        print(name, rows[name]["correct"], rows[name]["image_tokens"], "tokens", repr(rows[name]["answer"][:120]))
    pair = ask([{"type": "image_url", "image_url": {"url": url(fixtures / "text.png")}}, {"type": "image_url", "image_url": {"url": url(fixtures / "shapes.png")}},
                {"type": "text", "text": "There are two images. Reply with the text in the first image, then the colour of the circle in the second."}])
    pair["correct"] = "INKLING VISION 482" in pair["answer"].upper() and "red" in pair["answer"].lower()
    print("two images", pair["correct"], repr(pair["answer"][:120]))
    report = {"images": rows, "two_images": pair}
    if large:
        big = ask([{"type": "image_url", "image_url": {"url": url(large)}}, {"type": "text", "text": "How many distinct coloured shapes are in this image? Number only."}], 256)
        base = ask([{"type": "text", "text": "How many distinct coloured shapes are in this image? Number only."}], 32)
        big["image_tokens"] = big["prompt_tokens"] - base["prompt_tokens"]
        report["large"] = big
        print("large", big["image_tokens"], "tokens", big["seconds"], "s", repr(big["answer"][:40]))
    status = json.load(urllib.request.urlopen(target.BASE + "/status", timeout=10))
    report["status_images"] = status.get("images")
    report["memory_actual"] = status.get("memory_actual")
    report["all_ok"] = all(r["correct"] for r in rows.values()) and pair["correct"]
    Path(out).write_text(json.dumps(report, indent=1))
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
