"""
Quick Gemini diagnostic. Run from the backend folder:

    python gemini_check.py

1. Shows how big your screenshots are (huge images = slow requests).
2. Sends a tiny text request to each model and prints how long it took,
   or the exact error. This tells us whether Gemini itself is the problem
   or whether the big 3-screenshot request is.
"""

import os
import struct
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

from services.vision_ai import GeminiTimeout, _call_with_timeout, _model_chain

load_dotenv()

SHOT_DIR = Path(__file__).resolve().parent / "screenshots"
TEST_TIMEOUT = 60


def png_size(path):
    with open(path, "rb") as f:
        header = f.read(24)
    width, height = struct.unpack(">II", header[16:24])
    return width, height


print("=== Screenshots ===")
for shot in sorted(SHOT_DIR.glob("page_*.png")):
    w, h = png_size(shot)
    mb = shot.stat().st_size / 1_000_000
    print(f"{shot.name}: {w} x {h} px, {mb:.2f} MB")

print("\n=== Tiny text request per model ===")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

for model in _model_chain():
    start = time.monotonic()
    try:
        response = _call_with_timeout(
            lambda m=model: client.interactions.create(
                model=m,
                input=[{"type": "text", "text": "Reply with the single word: OK"}],
            ),
            TEST_TIMEOUT,
        )
        seconds = time.monotonic() - start
        text = (response.output_text or "").strip()[:40]
        print(f"{model}: OK in {seconds:.1f}s -> {text!r}")
    except GeminiTimeout:
        print(f"{model}: NO RESPONSE after {TEST_TIMEOUT}s")
    except Exception as error:
        seconds = time.monotonic() - start
        print(f"{model}: ERROR after {seconds:.1f}s -> {str(error)[:200]}")