# M3: vision

Date: 2026-12-11. Evidence lives in `~/AI/DwarfStar-Inkling/Manifests/evidence/m3/`.

* **Serving:** Splash loads the release checkpoint's BF16 vision tower (no `--language-only`).
  * Vision weights: 639,844,352 bytes (0.60 GiB).
  * Fixed runtime: 22,266,479,104 bytes (20.74 GiB).
  * Measured Metal memory: 20.37 GiB peak.
  * Loading the tower changed the instance identity (`language_only` is part of it), so Splash prepared a fresh data
    directory: `inkling2-mini.l3.b33abfa8c533`.
* **Image cost:** an image costs `ceil(W/40) × ceil(H/40) + 3` prompt tokens, from 20-pixel patches merged 2×2. Measured
  exactly:

  | Image | Size | Tokens | Time |
  |---|---|---:|---:|
  | Text banner | 640×160 | 67 | |
  | Shapes | 480×320 | 99 | |
  | Code screenshot | 640×288 | 131 | |
  | Large scene | 2048×1536 | 2,031 | 10 s |

* **Fixtures:** Inkling's own images with known answers, in `tests/fixtures/vision/` (`scripts/validate/vision/make_images.py`).

## Validated

* **API** (`scripts/validate/vision/direct_vision.py`):
  * the exact text ("INKLING VISION 482");
  * shape positions, colours and count;
  * a code screenshot's constant (4500) and its bug (`result = p` overwrites instead of accumulating);
  * two images in one request, answered in order;
  * a 2048×1536 scene's shape count.
* **Agent:** an ACP image block through `bin/dsink-acp` (Ask). The agent read the code screenshot correctly.
* **Workstation:**
  * An attached PNG is stored once by its hash in the chat's own folder; the transcript records only file, type and size.
  * The answer used the image ("A red circle is on the left").
  * A text-only follow-up remembered the green triangle.
  * Paste in the chat box feeds the same attachment path.

Not validated: video, PDFs as images, and image-heavy long contexts. Zed image paste belongs to the Zed milestone.
