from pathlib import Path
import threading
import time
import soundfile as sf
import numpy as np
from speech import Speech, ROOT
from brain import Conversation

start = time.monotonic()
s = Speech()
print("Loaded", time.monotonic()-start, flush=True)
cancel = threading.Event()
def render(text, name):
    path = ROOT / ".build" / (name + ".wav")
    start = time.monotonic()
    chunks = s.stream(text, "caramel-2-male", cancel)
    first = next(chunks)
    print("First chunk", time.monotonic()-start, flush=True)
    samples = np.concatenate([first, *chunks])
    assert np.isfinite(samples).all() and np.max(np.abs(samples)) > 0.01
    sf.write(path, samples, 48000)
    heard = s.transcribe(path.read_bytes())
    print("Heard", heard, flush=True)
    return heard

question = render("What's the capital of France?", "question")
assert "france" in question.lower()
chat = Conversation()
try:
    answer = chat.ask(question, cancel, print)
    print(answer, flush=True)
    assert "paris" in render(answer, "answer").lower()
finally:
    chat.close()
