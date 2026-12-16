"""Run Caramel-2 on one NVIDIA GPU and measure voice latency and VRAM."""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import importlib.util
from importlib.metadata import version
import json
from pathlib import Path
from datetime import datetime
import platform
import subprocess
import threading
import time
from urllib.request import urlopen

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".models"
REVISION = "c9d3330b16626cbbf49339387c67386326aed792"
WEIGHTS = {
    "config.json": "8e1d5c0363d9cc824d7ac4030c7e67234c4a518566d9ad15b9275b634d2b937e",
    "tokenizer.json": "f8984687e4a92a3503d521396d454b7d68e9fdaab2a0288eb3536c7c1aa4bc20",
    "model.safetensors": "8b450164f911c252e4bf3c6814acc4baf7c1c77d9c991fa0c129da07a87ff08a",
    "vocoder.safetensors": "ca9f684d651c06ce388a091300afac81675102c10a11b39f4454adc721fe1e73",
    "voices.safetensors": "d7d9b56e15e1a2be6a4200cfae415a86f3c91ef6122a85a1a35ff747dd6f76f1",
}
ENGINES = {
    "mlx": ("naklecha/caramel-2", "f44268ee688ffb1d857c65905e0e35a5e5dd30f8",
            "caramel.py", "d9950fcaf615df64dcf381fb87fc3a3ec9d662c6e0141121a87ee43009bae47b"),
    "torch": ("sanjeevafk/caramel-2-torch", "22ec0c6609e78f2d3fd9ad9d6b336f2b4432227a",
              "caramel_torch.py", "6eef17fa6eed1146d1bd0e2d76c31a5ea02d953a959770e4e0598375d06f1ba4"),
}
LINES = {
    "female": "The little red boat is waiting by the dock.",
    "male": "Hello, I'm Winston. How can I help you today?",
}


def verify(data, digest, name):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {name}. Refusing to load.")


def load_source(backend, fp16=False):
    repo, commit, name, digest = ENGINES[backend]
    source = CACHE / commit / name
    if not source.exists():
        with urlopen(f"https://raw.githubusercontent.com/{repo}/{commit}/{name}", timeout=45) as response:
            data = response.read()
        verify(data, digest, name)
        source.parent.mkdir(exist_ok=True, parents=True)
        source.write_bytes(data)
    data = source.read_bytes()
    verify(data, digest, name)
    spec = importlib.util.spec_from_file_location(source.stem, source)
    module = importlib.util.module_from_spec(spec)
    if fp16:
        # The pinned PyTorch port silently maps every non-BF16 request to FP32.
        # Change only its dtype selector in memory, after verifying the source.
        selector = b'self.dtype = torch.bfloat16 if dtype_name == "bf16" else torch.float32'
        if backend != "torch" or data.count(selector) != 1:
            raise ValueError("FP16 requires the supported PyTorch engine")
        data = data.replace(selector, b"self.dtype = torch.float16")
        exec(compile(data, str(source), "exec"), module.__dict__)
    else:
        spec.loader.exec_module(module)
    return module.CaramelEngine


def verify_fp16(engine):
    import torch
    if engine.dtype != torch.float16:
        raise RuntimeError(f"Expected FP16, got {engine.dtype}")
    params = list(engine.model.named_parameters())
    if not params or not engine.voices:
        raise RuntimeError("No acoustic weights or voices to verify")
    for voice, tensors in engine.voices.items():
        params.extend((f"{voice}.{key}", tensors[key]) for key in ("bk", "bv", "rk", "rv"))
    for name, tensor in params:
        if tensor.dtype != torch.float16:
            raise RuntimeError(f"Expected FP16 for {name}, got {tensor.dtype}")


def model_path(custom):
    if custom is None:
        from huggingface_hub import snapshot_download
        custom = Path(snapshot_download("naklecha/caramel-2", revision=REVISION,
                                        allow_patterns=list(WEIGHTS), local_dir=CACHE / "weights"))
    for name, digest in WEIGHTS.items():
        with (custom / name).open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                raise ValueError(f"Unexpected weights in {custom / name}. Check revision {REVISION}.")
    return custom


@contextmanager
def monitor(report):
    """Approximate board usage including context, libraries, and other applications."""
    try:
        proc = subprocess.Popen(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used",
                                 "--format=csv,noheader,nounits", "-lms", "100", "-i", "0"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except FileNotFoundError:
        yield
        return
    samples = []
    def read():
        for line in proc.stdout:
            try:
                name, driver, total, used = map(str.strip, line.split(","))
                samples.append(int(used))
                report.update(gpu=name, driver=driver, total_mib=int(total))
            except ValueError:
                continue
    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    try:
        yield
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait()
        thread.join()
        proc.stdout.close()
        if samples:
            report.update(initial_board_mib=samples[0], peak_board_mib=max(samples),
                          board_increase_mib=max(samples) - samples[0])


def runtime(backend, cpu, report, fp16=False):
    if backend == "mlx":
        import mlx.core as mx
        if not mx.cuda.is_available():
            raise RuntimeError("MLX CUDA unavailable. Check the WSL driver or try the torch backend.")
        mx.set_default_device(mx.gpu)
        mx.eval(mx.ones((64, 64), dtype=mx.bfloat16) @ mx.ones((64, 64), dtype=mx.bfloat16))
        report.update(version=version("mlx"), device=str(mx.device_info()), dtype="bf16")
        mx.reset_peak_memory()
        return {}, lambda: {"mlx_peak_mib": round(mx.get_peak_memory() / 2**20)}
    import torch
    report.update(version=torch.__version__)
    if cpu:
        torch.set_num_threads(5)
        report.update(device="cpu", dtype="fp32")
        return {"device": "cpu", "dtype_name": "fp32"}, lambda: {}
    if not torch.cuda.is_available():
        raise RuntimeError("PyTorch CUDA unavailable. Check nvidia-smi and the CUDA wheel.")
    if fp16:
        dtype = "fp16"
    else:
        dtype = "bf16" if torch.cuda.is_bf16_supported(including_emulation=False) else "fp32"
    report.update(device=torch.cuda.get_device_name(0), capability=torch.cuda.get_device_capability(0),
                  cuda=torch.version.cuda, dtype=dtype)
    torch.cuda.reset_peak_memory_stats()
    return {"device": "cuda:0", "dtype_name": dtype}, lambda: {
        "torch_allocated_peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
        "torch_reserved_peak_mib": round(torch.cuda.max_memory_reserved() / 2**20),
    }


def render(engine, voice, text, path, takes):
    start = time.perf_counter()
    first = None
    if takes:
        engine.generate(text, voice=voice, best_of=takes, output=path.resolve())
        elapsed = time.perf_counter() - start
        audio, rate = sf.read(path, dtype="float32")
    else:
        chunks = []
        for chunk in engine.stream(text, voice):
            if not chunks:
                first = round(1000 * (time.perf_counter() - start))
            chunks.append(chunk)
        elapsed = time.perf_counter() - start
        audio, rate = np.concatenate(chunks), 48000
    if (rate != 48000 or audio.ndim != 1 or audio.size < rate // 4
            or not np.isfinite(audio).all() or np.max(np.abs(audio)) < 0.001):
        raise ValueError(f"Bad or silent output from {voice}")
    if not takes:
        sf.write(path, audio, rate, subtype="PCM_24")
    seconds = len(audio) / rate
    return dict(file=path.name, expected=text, first_chunk_ms=first, audio_s=round(seconds, 3),
                elapsed_s=round(elapsed, 3), real_time_factor=round(elapsed / seconds, 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=ENGINES)
    parser.add_argument("--weights", type=Path, help="Reuse a verified local Caramel weights directory")
    parser.add_argument("--voice", choices=[*LINES, "both"], default="both")
    parser.add_argument("--text", help="Short English test sentence")
    parser.add_argument("--best-of", type=int, choices=range(1, 5), help="Full quality instead of streaming")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cpu-test", action="store_true", help="Explicit PyTorch CPU reference only")
    mode.add_argument("--fp16", action="store_true", help="Force FP16 acoustic inference on PyTorch CUDA")
    args = parser.parse_args()
    if args.cpu_test and args.backend != "torch":
        parser.error("--cpu-test requires torch")
    if args.fp16 and args.backend != "torch":
        parser.error("--fp16 requires torch (bash nvidia/run.sh torch --fp16)")
    if args.text is not None and not 1 <= len(args.text.strip()) <= 250:
        parser.error("Use one short line of up to 250 characters")
    result = {"backend": args.backend, "platform": platform.system(),
              "mode": f"best-of-{args.best_of}" if args.best_of else "stream", "runs": []}
    folder = HERE / "results" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f-") + args.backend)
    folder.mkdir(parents=True, exist_ok=False)
    print(f"Results: {folder}", flush=True)
    try:
        with (nullcontext() if args.cpu_test else monitor(result)):
            kwargs, peaks = runtime(args.backend, args.cpu_test, result, args.fp16)
            print(result, flush=True)
            Engine = load_source(args.backend, args.fp16)
            weights = model_path(args.weights)
            start = time.perf_counter()
            engine = Engine(weights, **kwargs)
            result["load_s"] = round(time.perf_counter() - start, 3)
            if args.fp16:
                verify_fp16(engine)
                result["fp16_verified"] = True
                print("Verified FP16 acoustic weights and voice caches. Vocoder uses FP32.", flush=True)
            for name, default in LINES.items():
                if args.voice not in ("both", name):
                    continue
                row = render(engine, "caramel-2-" + name, args.text or default,
                             folder / (name + ".wav"), args.best_of)
                row.update(peaks())
                result["runs"].append(row)
                print(row, flush=True)
    except Exception as exc:
        result["error"] = str(exc)
        raise
    finally:
        (folder / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    print("Listen to each WAV and compare with the expected line in metrics.json.")


if __name__ == "__main__":
    main()
