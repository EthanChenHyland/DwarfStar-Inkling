"""Tokenizer and chat-template round trip on Inkling 2 Mini's small metadata files only (no weights).

    <Inkling's Splash python> -I -B scripts/validate/template_roundtrip.py TARGET_DIR

Runs under the Python bundled with Inkling's own Splash runtime (it carries tokenizers, jinja2 and transformers; nothing
is installed anywhere). Prints one JSON object; exit status 0 only if every check passes.
"""
import json
import os
import sys
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
target = Path(sys.argv[1])
checks = {}


def check(name, ok, detail=None):
    checks[name] = {"ok": bool(ok), **({"detail": detail} if detail is not None else {})}


config = json.loads((target / "config.json").read_text())
generation = json.loads((target / "generation_config.json").read_text())
special = json.loads((target / "special_tokens_map.json").read_text())

from tokenizers import Tokenizer  # noqa: E402

tok = Tokenizer.from_file(str(target / "tokenizer.json"))
size = tok.get_vocab_size(with_added_tokens=True)
check("vocabulary size equals unpadded_vocab_size", size == config["text_config"]["unpadded_vocab_size"], size)
ids = {}
for token in special["additional_special_tokens"] + ["<|unused_200054|>", "<|unused_200056|>"]:
    encoded = tok.encode(token, add_special_tokens=False).ids
    ids[token] = encoded
check("every special token is one id", all(len(v) == 1 for v in ids.values()), {k: v for k, v in ids.items() if len(v) != 1})
eos = special["eos_token"]
check("eos token id matches config and generation_config",
      ids[eos] == [config["eos_token_id"]] == [generation["eos_token_id"]], {"eos": eos, "id": ids[eos], "config": config["eos_token_id"]})
check("pad token id matches generation_config", tok.token_to_id(special["pad_token"]) == generation["pad_token_id"], tok.token_to_id(special["pad_token"]))
check("image placeholder is the configured image token id", ids["<|unused_200054|>"] == [200054])
samples = ["What is 17 * 23?", "Écrivez une fonction — naïve café ☕ 你好 🙂", "def add(a, b):\n    return a + b\n\t# tabs\n",
           "  leading and trailing spaces  ", "<|message_user|> literal special text in user content"]
round_trip = {s: tok.decode(tok.encode(s, add_special_tokens=False).ids, skip_special_tokens=False) == s for s in samples}
check("text encode/decode round trip", all(round_trip.values()), round_trip)

from transformers import PreTrainedTokenizerFast  # noqa: E402

fast = PreTrainedTokenizerFast(tokenizer_file=str(target / "tokenizer.json"), eos_token=eos, pad_token=special["pad_token"])
fast.chat_template = (target / "chat_template.jinja").read_text()
tools = [{"type": "function", "function": {"name": "add", "description": "Add two integers.",
                                           "parameters": {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}}}}]
conversation = [
    {"role": "system", "content": "You are terse."},
    {"role": "user", "content": "What is 2 + 3?"},
    {"role": "assistant", "reasoning_content": "Use the tool.", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "add", "arguments": {"b": 3, "a": 2}}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "5"},
    {"role": "assistant", "content": "5"},
    {"role": "user", "content": "Thanks."},
]
rendered = fast.apply_chat_template(conversation, tools=tools, tokenize=False)
expected_pieces = [
    "<|message_system|>tool_declare<|content_xml|>", '"name":"add"', "<|message_system|><|content_text|>You are terse.<|end_message|>",
    "<|message_system|><|content_text|>Thinking effort level: 0.9<|end_message|>",
    "<|message_user|><|content_text|>What is 2 + 3?<|end_message|>",
    "<|message_model|><|content_thinking|>Use the tool.<|end_message|>",
    '<|message_model|>add<|content_invoke_tool_json|>{"name":"add","args":{"a":2,"b":3}}<|end_message|>',
    "<|message_tool|>add<|content_text|>5<|end_message|>", "<|message_model|><|content_text|>5<|end_message|><|content_model_end_sampling|>",
]
missing = [p for p in expected_pieces if p not in rendered]
check("chat template renders system, tools, reasoning, tool call, tool result and effort", not missing, missing or len(rendered))
order = [rendered.index(p) for p in expected_pieces[2:] if p in rendered]
check("chat template keeps message order", order == sorted(order))
encoded = fast(rendered, add_special_tokens=False)["input_ids"]
check("rendered prompt decodes back exactly", fast.decode(encoded, skip_special_tokens=False) == rendered)
check("rendered prompt special tokens are single ids", encoded.count(ids["<|message_model|>"][0]) == rendered.count("<|message_model|>"))
efforts = {}
for effort, value in (("none", "0"), ("minimal", "0.1"), ("low", "0.2"), ("medium", "0.7"), ("high", "0.9"), ("xhigh", "0.99"), ("max", "0.99")):
    text = fast.apply_chat_template(conversation[1:2], tokenize=False, reasoning_effort=effort)
    efforts[effort] = f"Thinking effort level: {value}<|end_message|>" in text
check("reasoning_effort maps none..xhigh to the template's values", all(efforts.values()), efforts)


def raises(**kwargs):
    try:
        fast.apply_chat_template(kwargs.pop("messages", conversation[1:2]), tokenize=False, **kwargs)
    except Exception as error:  # noqa: BLE001
        return type(error).__name__
    return None


bad_args = [{"role": "user", "content": "x"}, {"role": "assistant", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "add", "arguments": '{"a": 1}'}}]}]
check("template refuses string tool arguments", raises(messages=bad_args) is not None, raises(messages=bad_args))
check("template refuses an unknown reasoning effort", raises(reasoning_effort="extreme") is not None)
check("template refuses audio", raises(messages=[{"role": "user", "content": [{"type": "audio"}]}]) is not None)
check("loop_config is 3 passes over layers 6-17, not variable",
      config["text_config"]["loop_config"] == {"core_start": 6, "core_end": 18, "num_passes": 3, "gate_rank": 64, "is_varloop": False},
      config["text_config"]["loop_config"])
ok = all(c["ok"] for c in checks.values())
print(json.dumps({"ok": ok, "checks": checks, "rendered_example_chars": len(rendered)}, indent=1, ensure_ascii=False))
sys.exit(0 if ok else 1)
