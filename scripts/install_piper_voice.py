"""Install the optional on-prem neural voice for Forge (Piper) for local, non-Docker runs.

    pip install piper-tts
    python scripts/install_piper_voice.py                      # default British male voice
    python scripts/install_piper_voice.py --voice en_US/ryan/high/en_US-ryan-high

Restart the backend afterwards; /api/v1/voice/config will report "active_synthesis": "piper".
A custom voice trained with Piper's training recipes can be placed at ml/voices/forge.onnx
(+ forge.onnx.json) to give the platform its own branded voice.
"""

import argparse
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en"

ap = argparse.ArgumentParser()
ap.add_argument("--voice", default="en_GB/alan/medium/en_GB-alan-medium")
ap.add_argument("--out", default="ml/voices/forge.onnx")
a = ap.parse_args()
out = Path(a.out)
out.parent.mkdir(parents=True, exist_ok=True)
for suffix in ("", ".json"):
    url = f"{BASE}/{a.voice}.onnx{suffix}"
    print("downloading", url)
    urllib.request.urlretrieve(url, f"{out}{suffix}")
print("installed", out)
