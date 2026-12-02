"""Speech synthesis engines for the Forge voice.

Engine chain:
1. **Piper** — an open neural TTS that runs fully on-prem. Enabled when the ``piper-tts``
   package is installed and a voice model exists at ``VOICE_PIPER_MODEL`` (an ``.onnx`` file
   plus its ``.onnx.json`` config). Install with ``scripts/install_piper_voice.py`` or build the
   backend image with ``ENABLE_PIPER=true``. A custom voice trained with Piper's recipes can be
   dropped in at the same path — that is how a company gets its own branded voice.
2. **Browser** — when Piper is not available the API answers 503 and the UI speaks with the
   browser's speech engine using the Forge persona (voice, rate, pitch).
"""

from __future__ import annotations

import io
import threading
import wave
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logging import logger


class PiperEngine:
    def __init__(self, model_path: str | None = None) -> None:
        self.model_path = Path(model_path or settings.VOICE_PIPER_MODEL)
        self._voice: Any = None
        self._error: str | None = None
        self._lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        try:
            import piper  # noqa: F401

            pkg = True
        except Exception:
            pkg = False
        return {
            "name": "piper",
            "package_installed": pkg,
            "model_path": str(self.model_path),
            "model_present": self.model_path.exists(),
            "available": pkg and self.model_path.exists() and self._error is None,
            "error": self._error,
        }

    @property
    def available(self) -> bool:
        return bool(self.status()["available"])

    def _load(self) -> Any:
        if self._voice is None:
            with self._lock:
                if self._voice is None:
                    from piper import PiperVoice

                    self._voice = PiperVoice.load(str(self.model_path))
                    logger.info(f"Piper voice loaded from {self.model_path}")
        return self._voice

    def synthesize(self, text: str) -> bytes:
        """Return a WAV file for ``text``."""
        try:
            voice = self._load()
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                if hasattr(voice, "synthesize_wav"):  # piper-tts >= 1.3
                    try:
                        from piper import SynthesisConfig

                        voice.synthesize_wav(text, wf, syn_config=SynthesisConfig(length_scale=settings.VOICE_PIPER_LENGTH_SCALE))
                    except ImportError:
                        voice.synthesize_wav(text, wf)
                else:  # older API
                    voice.synthesize(text, wf, length_scale=settings.VOICE_PIPER_LENGTH_SCALE)
            return buf.getvalue()
        except Exception as exc:
            self._error = f"{exc.__class__.__name__}: {exc}"
            logger.warning(f"Piper synthesis failed, falling back to browser voice: {self._error}")
            raise


piper_engine = PiperEngine()
