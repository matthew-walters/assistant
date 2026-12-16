import io
import os
from pathlib import Path
import re
import sys
import textwrap

from brain import Cancelled, ROOT


def spoken_lines(answer):
    """Read the lead aloud, leaving technical details in the window."""
    text = answer.strip().split("\n\n", 1)[0].split("```", 1)[0]
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+|.*?|`[^`]+`|[*#_~>|]", " ", text)
    text = " ".join(text.split())
    # Periods in times and titles should not break a short reply into many clips.
    text = re.sub(r"\b([aApP])\.m\.", lambda m: m[1].upper() + " M", text)
    text = re.sub(r"\b(St|Dr|Mr|Ms|Mrs)\. ", r"\1 ", text)
    lines = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        lines.extend(textwrap.wrap(sentence, width=155, break_long_words=False, break_on_hyphens=False))
    return lines[:3] or ["I've put the details on screen."]


class Speech:
    def __init__(self):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["NUMBA_CACHE_DIR"] = str(ROOT / ".build" / "numba")
        sys.path.insert(0, str(ROOT.parent / "caramel-2"))
        from caramel import CaramelEngine
        import mlx_whisper
        self.whisper = mlx_whisper
        self.engine = CaramelEngine()

    def transcribe(self, data):
        import numpy as np
        import soundfile as sf
        from scipy.signal import resample_poly
        from math import gcd
        audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        mono = audio.mean(axis=1)
        if len(mono) < rate * 0.25 or np.max(np.abs(mono)) < 0.006:
            raise ValueError("No speech detected. Hold the button while speaking.")
        if rate != 16000:
            factor = gcd(rate, 16000)
            mono = resample_poly(mono, 16000 // factor, rate // factor)
        result = self.whisper.transcribe(mono, path_or_hf_repo=str(ROOT / ".models" / "whisper"),
                                         language="en", temperature=0.0, verbose=None)
        text = result["text"].strip()
        if not text:
            raise ValueError("I couldn't hear that. Check your microphone and try again.")
        return text

    def stream(self, answer, voice, cancel):
        import numpy as np
        for line in spoken_lines(answer):
            if cancel.is_set():
                raise Cancelled()
            for chunk in self.engine.stream(line, voice):
                if cancel.is_set():
                    raise Cancelled()
                yield np.clip(np.asarray(chunk, dtype=np.float32).reshape(-1), -1, 1)
            yield np.zeros(7200, dtype=np.float32)

    def speak(self, answer, voice, cancel):
        import sounddevice as sd
        import mlx.core as mx
        import queue
        import threading
        # Let Metal generate the next chunk while Core Audio plays the last.
        buffer = queue.Queue()
        failures = []
        def play():
            try:
                with sd.OutputStream(samplerate=48000, channels=1, dtype="float32", latency="low") as output:
                    while (chunk := buffer.get()) is not None:
                        for offset in range(0, len(chunk), 1920):
                            if cancel.is_set():
                                output.abort()
                                return
                            output.write(chunk[offset:offset + 1920])
            except Exception as exc:
                failures.append(exc)
        player = threading.Thread(target=play)
        player.start()
        try:
            for chunk in self.stream(answer, voice, cancel):
                if failures:
                    break
                buffer.put(chunk)
        finally:
            buffer.put(None)
            player.join()
            mx.clear_cache()
        if failures:
            raise failures[0]
