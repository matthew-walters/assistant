import hashlib
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

from nvidia import speak


class NvidiaTests(unittest.TestCase):
    def test_linux_and_windows_sources(self):
        self.assertEqual(set(speak.ENGINES), {"mlx", "torch"})
        for _, commit, _, digest in speak.ENGINES.values():
            self.assertEqual(len(commit), 40)
            self.assertEqual(len(bytes.fromhex(digest)), 32)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            speak.verify(b"changed", hashlib.sha256(b"original").hexdigest(), "test")

    def test_gpu_only(self):
        torch = Mock(__version__="test")
        torch.cuda.is_available.return_value = False
        with patch.dict("sys.modules", torch=torch):
            with self.assertRaisesRegex(RuntimeError, "CUDA unavailable"):
                speak.runtime("torch", False, {})

    def test_precision(self):
        torch = Mock(__version__="test")
        with patch.dict("sys.modules", torch=torch):
            for supported, expected in [(True, "bf16"), (False, "fp32")]:
                torch.cuda.is_bf16_supported.return_value = supported
                options, _ = speak.runtime("torch", False, {})
                self.assertEqual(options, {"device": "cuda:0", "dtype_name": expected})

    def test_monitor(self):
        with patch("nvidia.speak.subprocess.Popen") as proc:
            proc.return_value.stdout = StringIO(
                "GPU, 580, 32000, 123\nGPU, 580, 32000, 4130\nGPU, 580, 32000, 130\n")
            report = {}
            with speak.monitor(report):
                pass
            self.assertEqual(report["peak_board_mib"], 4130)
            self.assertEqual(report["board_increase_mib"], 4007)

    def test_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = Mock()
            engine.stream.return_value = [np.full(12000, 0.1), np.full(12000, -0.1)]
            path = Path(temp) / "sample.wav"
            row = speak.render(engine, "voice", "hello", path, None)
            self.assertEqual(row["audio_s"], 0.5)
            self.assertEqual(sf.info(path).samplerate, 48000)
            self.assertIsNotNone(row["first_chunk_ms"])
            engine.stream.return_value = [np.zeros(48000)]
            with self.assertRaisesRegex(ValueError, "silent"):
                speak.render(engine, "voice", "hello", path, None)
