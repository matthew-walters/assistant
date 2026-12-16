"""Newline-delimited JSON over private pipes to the menu bar app."""
import base64
import json
import os
import queue
import sys
import threading

from brain import Conversation, Cancelled
from speech import Speech

jobs = queue.Queue()


def emit(job, kind, text=""):
    print(json.dumps({"id": job.get("id", 0), "event": kind, "text": text}), flush=True)


def read_commands():
    active = threading.Event()
    muted = threading.Event()
    for line in sys.stdin:
        job = json.loads(line)
        if job["op"] == "mute":
            muted.set()
            continue
        active.set()
        if job["op"] == "cancel":
            continue
        active, muted = threading.Event(), threading.Event()
        jobs.put((job, active, muted))
    active.set()
    jobs.put(None)


class StopPlayback:
    def __init__(self, cancel, muted):
        self.cancel, self.muted = cancel, muted

    def is_set(self):
        return self.cancel.is_set() or self.muted.is_set()


def run():
    threading.Thread(target=read_commands, daemon=True).start()
    try:
        speech = Speech()
    except Exception as exc:
        emit({}, "fatal", str(exc))
        return
    emit({}, "ready")
    chat = None
    scope = None
    try:
        while (entry := jobs.get()) is not None:
            job, cancel, muted = entry
            if cancel.is_set():
                continue
            def status(label):
                emit(job, "status", label)
            try:
                folder = job.get("folder") or None
                if job["op"] == "reset" or scope != folder:
                    if chat:
                        chat.close()
                    chat, scope = None, folder
                if job["op"] == "reset":
                    continue
                text = job.get("text", "").strip()
                if job.get("audio"):
                    status("Transcribing")
                    text = speech.transcribe(base64.b64decode(job["audio"], validate=True))
                    if cancel.is_set():
                        continue
                    emit(job, "draft" if folder else "heard", text)
                    if folder:
                        continue
                if not text:
                    raise ValueError("No question received.")
                if chat is None:
                    chat = Conversation(folder)
                status("Thinking")
                area = job.get("area", "").strip()
                if area and not folder:
                    text = f"Search area for nearby places: {area}\n{text}"
                answer = chat.ask(text, cancel, status)
                emit(job, "answer", answer)
                stop = StopPlayback(cancel, muted)
                if job.get("speak", True) and not stop.is_set():
                    status("Speaking")
                    speech.speak(answer, job.get("voice", "caramel-2-male"), stop)
            except Cancelled:
                pass
            except Exception as exc:
                emit(job, "error", str(exc)[:400])
            finally:
                emit(job, "done")
    finally:
        if chat:
            chat.close()


if __name__ == "__main__":
    run()
