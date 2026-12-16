import io
import os
import queue
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import numpy as np
import soundfile as sf
from brain import Cancelled, Conversation, environment, command
from speech import Speech, spoken_lines


class Tests(unittest.TestCase):
    def test_no_api_keys(self):
        with patch.dict(os.environ, OPENAI_API_KEY="unused", CODEX_API_KEY="unused", OPENAI_BASE_URL="unused"):
            self.assertFalse({"CODEX_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"} & environment().keys())

    def test_login_required_before_thread(self):
        for account in (None, {"type": "apiKey"}, {"type": "amazonBedrock"}):
            chat = Conversation()
            chat.connect = Mock()
            chat.request = Mock(return_value={"account": account})
            with self.assertRaisesRegex(RuntimeError, "ChatGPT"):
                chat.ask("hello", threading.Event(), print)
            chat.request.assert_called_once_with("account/read", {"refreshToken": False})

    def test_read_only_default(self):
        chat = Conversation()
        chat.request = Mock(return_value={"modelProvider": "openai", "sandbox": {"type": "workspaceWrite"}})
        with self.assertRaisesRegex(RuntimeError, "permissions"):
            chat.start()
        self.assertEqual(chat.request.call_args.args[1]["sandbox"], "read-only")
        self.assertIn("shell_tool", command(None))
        self.assertNotIn("shell_tool", command(Path.cwd()))

    def test_interrupt(self):
        chat = Conversation()
        chat.cancel = threading.Event()
        chat.cancel.set()
        with self.assertRaises(Cancelled):
            chat.receive()

    def test_approval_not_granted(self):
        chat = Conversation()
        chat.cancel = threading.Event()
        chat.deadline = time.monotonic() + 1
        chat.inbox = queue.Queue()
        chat.inbox.put({"id": 1, "method": "item/commandExecution/requestApproval"})
        chat.inbox.put({"id": 2, "result": {}})
        chat.send = Mock()
        self.assertEqual(chat.receive()["id"], 2)
        self.assertIn("error", chat.send.call_args.args[0])

    def test_only_speak_lead(self):
        self.assertEqual(spoken_lines("**Hello.** See [this](https://example.com).\n\n`extra`"),
                         ["Hello.", "See this."])
        self.assertEqual(len(spoken_lines("One! Two! Three! Four!")), 3)
        self.assertNotIn("rm", spoken_lines("```sh\nrm\n```")[0])

    def test_times(self):
        self.assertEqual(spoken_lines("St. Lawrence is open nine a.m. to seven p.m."),
                         ["St Lawrence is open nine A M to seven P M"])

    def test_skip_silence(self):
        audio = io.BytesIO()
        sf.write(audio, np.zeros(16000), 16000, format="WAV")
        with self.assertRaisesRegex(ValueError, "No speech"):
            Speech.__new__(Speech).transcribe(audio.getvalue())

    def test_voice_format(self):
        audio = io.BytesIO()
        sf.write(audio, np.ones(16000) * 0.1, 16000, format="WAV", subtype="PCM_16")
        speech = Speech.__new__(Speech)
        speech.whisper = Mock()
        speech.whisper.transcribe.return_value = {"text": "  yes  "}
        self.assertEqual(speech.transcribe(audio.getvalue()), "yes")
        self.assertEqual(speech.whisper.transcribe.call_args.args[0].shape, (16000,))
