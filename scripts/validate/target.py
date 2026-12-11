"""The model a validation script runs against: DSINK_MODEL (default the official inkling2-mini), resolved from the catalog
to its port, base URL, served id and profile (Inkling M8: the same scripts validate the abliterated build)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import catalog  # noqa: E402

MODEL_ID = os.environ["DSINK_MODEL"]
MODEL = catalog.model(MODEL_ID)
PORT = MODEL["port"]
BASE = f"http://127.0.0.1:{PORT}"
SERVED = MODEL["served_model_id"]
PROFILE = next(p["id"] for p in catalog.profiles() if p["model"] == MODEL_ID)
