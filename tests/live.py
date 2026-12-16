import threading
from brain import Conversation
chat = Conversation()
try:
    first = chat.ask("What is six times seven? Answer in three words.", threading.Event(), print)
    print(first)
    assert "forty" in first.lower() or "42" in first
    second = chat.ask("Double that result. Answer in three words.", threading.Event(), print)
    print(second)
    assert "eighty" in second.lower() or "84" in second
finally:
    chat.close()
