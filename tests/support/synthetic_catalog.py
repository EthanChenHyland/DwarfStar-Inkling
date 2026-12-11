"""A synthetic three-model catalog for tests of generic multi-model code (the lifecycle state machine).

DwarfStar Inkling ships two models (inkling2-mini and, since M8, inkling2-mini-abliterated). The switching logic it inherited from DwarfStar Q4 is model-agnostic, so its tests run against
this catalog: the real Inkling catalog plus two made-up models, "alpha" and "beta", on Inkling-range ports. They are never
written to config/ and never shipped.
"""
import copy

from dsink import catalog


def build() -> dict:
    real = catalog.load()
    synthetic = copy.deepcopy(real)
    base = real["models"]["inkling2-mini"]
    for order, (model_id, name, port, efforts) in enumerate(
            (("alpha", "Alpha", 8233, ["low", "high"]), ("beta", "Beta", 8234, ["none", "low", "high", "xhigh"])), start=2):
        model = copy.deepcopy(base)
        model.update(id=model_id, display_name=name, short_name=name, port=port, order=order, default=False,
                     served_model_id=model_id, reasoning_efforts=efforts)
        synthetic["models"][model_id] = model
    profiles = synthetic["profile_file"]["profiles"]
    for model_id in ("alpha", "beta"):
        for effort in synthetic["models"][model_id]["reasoning_efforts"]:
            profiles.append({"id": f"{model_id}-{effort}", "model": model_id, "reasoning_effort": effort})
    catalog._validate(synthetic)
    return synthetic
