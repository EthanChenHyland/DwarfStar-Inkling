"""M7: Inkling at practical contexts up to 128K, live on 127.0.0.1:8230. For each target length: a deterministic,
non-repeating synthetic document with three facts planted at 10%, 50% and 90%; one request retrieving all three (greedy,
effort high), then a second question on the same document (prefix reuse). Records prompt tokens, prefill time and rate,
decode rate, reused tokens, correctness and Splash's Metal memory after each request.

    python3 -B scripts/validate/context_ladder.py OUT.json [TARGET_TOKENS ...]
"""
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target as model_under_test  # noqa: E402

URL = model_under_test.BASE
SUBJECTS = "the archivist the harbour master the surveyor the glassblower the cartographer the beekeeper the clockmaker the ferryman the weaver the astronomer".split(" the ")
VERBS = ["catalogued", "repaired", "measured", "painted", "described", "counted", "examined", "polished", "recorded", "traded"]
OBJECTS = ["a brass compass", "seven lanterns", "the north wall", "an old ledger", "the river stones", "a cedar chest", "the tide tables",
           "four copper bells", "the orchard gate", "a cracked mirror", "the signal tower", "twelve wool bales"]
PLACES = ["near the eastern quay", "before the autumn fair", "in the upper gallery", "beside the mill race", "after the long rain",
          "under the market arches", "at the edge of the salt flats", "during the lantern festival"]
FACTS = [("The vault combination is 4417-KESTREL.", "4417-KESTREL"), ("The courier's name is Odalys Fenwright.", "Odalys Fenwright"),
         ("The final shipment weighed 389 kilograms.", "389")]


def document(words_target, seed=11):
    rng = random.Random(seed)
    sentences, words = [], 0
    while words < words_target:
        s = f"{rng.choice(SUBJECTS).strip().capitalize()} {rng.choice(VERBS)} {rng.choice(OBJECTS)} {rng.choice(PLACES)}, on day {rng.randint(1, 9000)}."
        sentences.append(s)
        words += len(s.split())
    for fraction, (fact, _) in zip((0.1, 0.5, 0.9), FACTS):
        sentences.insert(int(len(sentences) * fraction), fact)
    return " ".join(sentences)


def post(body, timeout=3600):
    t0 = time.monotonic()
    v = json.load(urllib.request.urlopen(urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps(body).encode(),
                                                                headers={"Content-Type": "application/json"}), timeout=timeout))
    return v, time.monotonic() - t0


def status():
    return json.load(urllib.request.urlopen(URL + "/status", timeout=10))


def ask(doc, question, max_tokens=1536):
    body = {"model": model_under_test.SERVED, "temperature": 0, "reasoning_effort": "high", "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": "Read this log carefully.\n\n" + doc + "\n\n" + question}]}
    before = status()
    v, seconds = post(body)
    after = status()
    t = v.get("timings") or {}
    reused = (after.get("cache") or {}).get("reused_tokens", 0) - (before.get("cache") or {}).get("reused_tokens", 0)
    return {"answer": v["choices"][0]["message"].get("content") or "", "finish": v["choices"][0]["finish_reason"],
            "prompt_tokens": v["usage"]["prompt_tokens"], "completion_tokens": v["usage"]["completion_tokens"], "seconds": round(seconds, 1),
            "prompt_ms": t.get("prompt_ms"), "prefill_tok_s": t.get("prompt_per_second"), "decode_tok_s": t.get("predicted_per_second"),
            "reused_tokens": reused, "metal_peak_gib": round((after.get("memory_actual") or {}).get("peak_bytes", 0) / 2**30, 2),
            "metal_current_gib": round((after.get("memory_actual") or {}).get("current_bytes", 0) / 2**30, 2)}


def main(out, *targets):
    targets = [int(x) for x in targets] or [8192, 32768, 65536, 126000]
    ratio = None
    rows = []
    for target in targets:
        if ratio is None:  # calibrate words -> tokens once
            probe = document(2000)
            ratio = ask(probe, "Reply OK.", 16)["prompt_tokens"] / len(probe.split())
        doc = document(int((target - 200) / ratio))
        first = ask(doc, "Answer three questions from the log, one line each: 1) What is the vault combination? 2) What is the courier's name? "
                         "3) How much did the final shipment weigh?")
        found = {expected: expected.lower() in first["answer"].lower() for _, expected in FACTS}
        second = ask(doc, "From the same log: what is the courier's name? Name only.", 512)
        row = {"target": target, "first": first, "facts_found": found, "all_found": all(found.values()), "second": second,
               "second_correct": "fenwright" in second["answer"].lower()}
        rows.append(row)
        print(target, first["prompt_tokens"], "tok", first["seconds"], "s", first["prefill_tok_s"] and round(first["prefill_tok_s"]), "prefill tok/s",
              first["decode_tok_s"] and round(first["decode_tok_s"], 1), "decode tok/s | found", found, "| reuse", second["reused_tokens"],
              second["seconds"], "s", "ok" if row["second_correct"] else "WRONG", "| metal peak", first["metal_peak_gib"], flush=True)
        json.dump({"rows": rows, "ratio": ratio}, open(out, "w"), indent=1)
    return 0 if all(r["all_found"] and r["second_correct"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
