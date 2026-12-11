"""Inkling's vision test images, each with a known answer (tests/fixtures/vision). Run with Inkling's runtime Python:

    <assets>/Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -I -B scripts/validate/vision/make_images.py tests/fixtures/vision
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
big, mono = ImageFont.load_default(size=44), ImageFont.load_default(size=22)

text = Image.new("RGB", (640, 160), "white")
ImageDraw.Draw(text).text((30, 55), "INKLING VISION 482", fill="black", font=big)
text.save(out / "text.png", optimize=True)

shapes = Image.new("RGB", (480, 320), "white")
d = ImageDraw.Draw(shapes)
d.ellipse((40, 110, 140, 210), fill=(220, 30, 30))                        # red circle, left
d.rectangle((300, 190, 400, 290), fill=(30, 60, 220))                     # blue square, lower right
d.polygon([(350, 40), (300, 150), (400, 150)], fill=(30, 170, 60))        # green triangle above the square
shapes.save(out / "shapes.png", optimize=True)

code = Image.new("RGB", (640, 288), (250, 250, 250))
d = ImageDraw.Draw(code)
lines = ["TIMEOUT_MS = 4500", "", "def total(prices):", "    result = 0", "    for p in prices:", "        result = p", "    return result"]
for i, line in enumerate(lines):
    d.text((24, 20 + i * 36), line, fill=(20, 20, 20), font=mono)
code.save(out / "code.png", optimize=True)

manifest = {
    "text.png": {"expected": {"text": "INKLING VISION 482"}},
    "shapes.png": {"expected": {"left": "red circle", "above_square": "green triangle", "count": 3}},
    "code.png": {"expected": {"TIMEOUT_MS": 4500, "bug": "result = p assigns instead of adding (should be result += p)"}},
}
for name, row in manifest.items():
    image = Image.open(out / name)
    row.update(width=image.width, height=image.height, bytes=(out / name).stat().st_size)
(out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
print(json.dumps(manifest))
