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

    def test_force_fp16_overrides_gpu_detection(self):
        torch = Mock(__version__="test")
        with patch.dict("sys.modules", torch=torch):
            for supported in (True, False):
                torch.cuda.is_bf16_supported.return_value = supported
                report = {}
                options, _ = speak.runtime("torch", False, report, fp16=True)
                self.assertEqual(options, {"device": "cuda:0", "dtype_name": "fp16"})
                self.assertEqual(report["dtype"], "fp16")
            torch.cuda.is_bf16_supported.assert_not_called()

    def test_fp16_rejects_mlx_and_cpu(self):
        for args in (["mlx", "--fp16"], ["torch", "--cpu-test", "--fp16"]):
            with patch("sys.argv", ["speak.py", *args]), patch("sys.stderr", StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    speak.main()
                self.assertEqual(caught.exception.code, 2)

    def test_fp16_verified_engine(self):
        source = b'''import torch
class CaramelEngine:
    def __init__(self, dtype_name):
        self.dtype = torch.bfloat16 if dtype_name == "bf16" else torch.float32
'''
        torch = Mock()
        with tempfile.TemporaryDirectory() as temp, patch.dict("sys.modules", torch=torch):
            path = Path(temp) / "revision" / "engine.py"
            path.parent.mkdir()
            path.write_bytes(source)
            pin = ("repo", "revision", path.name, hashlib.sha256(source).hexdigest())
            with patch.object(speak, "CACHE", Path(temp)), patch.dict(speak.ENGINES, torch=pin):
                engine = speak.load_source("torch", fp16=True)("fp16")
                self.assertEqual(engine.dtype, torch.float16)
                self.assertEqual(path.read_bytes(), source)
                self.assertEqual(speak.load_source("torch")("bf16").dtype, torch.bfloat16)
                path.write_bytes(source + b"# modified")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    speak.load_source("torch", fp16=True)
            engine.model = Mock()
            weight = Mock(dtype=torch.float16)
            engine.model.named_parameters.return_value = [("weight", weight)]
            engine.voices = {"voice": {k: Mock(dtype=torch.float16) for k in ("bk", "bv", "rk", "rv")}}
            speak.verify_fp16(engine)
            weight.dtype = torch.float32
            with self.assertRaisesRegex(RuntimeError, "weight"):
                speak.verify_fp16(engine)
            weight.dtype = torch.float16
            engine.voices["voice"]["bk"].dtype = torch.bfloat16
            with self.assertRaisesRegex(RuntimeError, "voice.bk"):
                speak.verify_fp16(engine)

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
