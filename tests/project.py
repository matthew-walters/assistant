"""Exercise project mode inside a throwaway folder."""
import tempfile
import threading
from pathlib import Path
from brain import Conversation, ROOT

with tempfile.TemporaryDirectory(dir=ROOT / ".build") as path:
    chat = Conversation(path)
    try:
        answer = chat.ask("Create just one file, sample.txt, containing only the word hello. No other changes.",
                          threading.Event(), print)
        print(answer)
        assert Path(path, "sample.txt").read_text().strip() == "hello"
    finally:
        chat.close()
