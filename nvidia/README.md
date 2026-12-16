# Caramel-2 speech on NVIDIA

This standalone test runs on the PC. It does not require a Mac, SSH, a microphone, Codex login, or an API key. It tests the speech engine used by Winston. The menu bar and microphone app remain macOS-only.

**Validation status** — Both voices were intelligible in the PyTorch CPU reference run. Linux MLX detected an RTX 5090 and loaded the original weights. The first synthesis attempt failed during CUDA kernel compilation with system headers. The pinned CUDA headers still need a GPU retest. Windows and Linux PyTorch CUDA have passed dependency resolution only.

## First run on Ubuntu or WSL2

Use Ubuntu 22.04 or newer on x86-64. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) inside Ubuntu and use an up-to-date NVIDIA driver. WSL2 uses the Windows driver. [NVIDIA advises against installing a Linux display driver in WSL](https://docs.nvidia.com/cuda/wsl-user-guide/index.html). In WSL, keep the checkout in your Linux home directory for faster model loads.

Run from the repository root.

```sh
nvidia-smi
bash nvidia/run.sh
```

Confirm the first command shows your GPU. The launcher uses Python 3.12 and [Caramel-2's original MLX code](https://github.com/naklecha/caramel-2/tree/f44268ee688ffb1d857c65905e0e35a5e5dd30f8) with `mlx[cuda]==0.32.5`. This selects MLX CUDA 12 on Linux. Use current drivers compatible with Blackwell and the CUDA 12.9 libraries resolved by this build. See the [version-specific MLX requirements](https://github.com/ml-explore/mlx/blob/v0.32.5/docs/src/install.rst).

If an earlier run failed with `__NV_SILENCE_DEPRECATION_BEGIN` in `/usr/local/cuda/include`, rerun `bash nvidia/run.sh` after updating the checkout. The launcher now installs matching CUDA 12.9 headers and NVRTC in the same Python environment. [MLX checks these headers first](https://github.com/ml-explore/mlx/blob/v0.32.5/mlx/backend/cuda/jit_module.cpp#L86-L105). You can keep your system toolkit and cached model weights.

If MLX fails, or to compare backends, run the [PyTorch port by sanjeevafk](https://github.com/sanjeevafk/caramel-2-torch/tree/22ec0c6609e78f2d3fd9ad9d6b336f2b4432227a). Both backends use the same original weights.

```sh
bash nvidia/run.sh torch
```

## Native Windows

Install [uv for Windows](https://docs.astral.sh/uv/getting-started/installation/) and run these in PowerShell from the repository root.

```powershell
nvidia-smi
.\nvidia\run.cmd
```

This uses a pinned [PyTorch CUDA 12.8](https://pytorch.org/blog/pytorch-2.7/) wheel with Blackwell support. Native Windows skips MLX because the pinned MLX package enables its CUDA extras on Linux. Each launcher exits on a missing CUDA backend. Only the explicit PyTorch `--cpu-test` option permits CPU execution.

## Test FP16 on PyTorch CUDA

On Linux or WSL2, run the same two prompts with automatic precision and then forced FP16.

```sh
bash nvidia/run.sh torch
bash nvidia/run.sh torch --fp16
```

On native Windows, use `.\nvidia\run.cmd` and then `.\nvidia\run.cmd --fp16`.

By default PyTorch chooses BF16 on the RTX 3080 Ti and 5090, and FP32 on the T4. The experimental `--fp16` flag bypasses that choice on all three GPUs. The launcher adapts the pinned PyTorch engine in memory after SHA-256 verification. It checks every acoustic parameter and voice key/value tensor before synthesis and stops on a precision mismatch. The vocoder stays in FP32. This flag is unavailable with MLX or `--cpu-test`.

Check for `"dtype": "fp16"` and `"fp16_verified": true` in `metrics.json`. Listen for distortion, dropped words and premature stops. Compare the second voice's `first_chunk_ms` and `real_time_factor` between runs. Test on a T4 separately to measure G4dn performance.

## What the test does

The first run downloads the engine source at a fixed commit, the five [Cloudy Caramel-2 files](https://huggingface.co/naklecha/caramel-2/tree/c9d3330b16626cbbf49339387c67386326aed792), and runtime libraries. Allow several GB for CUDA packages in addition to the 2.4 GB model. Source and weights are SHA-256 checked before loading. Each OS has its own dependency cache. Reuse downloaded weights via `--weights` with an absolute path. The Mac app and its Python environment are independent.

Each run writes two mono 48 kHz WAVs and a metrics.json file to a new directory under `nvidia/results/`. Listen to both in full, including the last word, and compare to the expected text. The automated checks catch silence, invalid samples and bad formats. They cannot verify pronunciation.

- Female — “The little red boat is waiting by the dock.”
- Male — “Hello, I'm Winston. How can I help you today?”

The default measures streaming, including first-chunk latency after model load. A real-time factor below one means synthesis outruns playback. The first voice includes cold initialization. The second uses the same warm engine. For another line or to compare the heavier four-take path, use the following examples. Full generation benefits from FFmpeg with libopus available on PATH.

```sh
bash nvidia/run.sh --voice male --text "The train arrives at seven."
bash nvidia/run.sh torch --best-of 4
```

## How small a GPU could work?

Ray tracing hardware is unused. The relevant limits are CUDA compute capability, supported number formats, memory bandwidth, and available VRAM.

- [MLX 0.32.5](https://github.com/ml-explore/mlx/blob/v0.32.5/docs/src/install.rst) lists SM 7.5 as its CUDA floor. That describes the runtime, not a verified minimum for Caramel. The original model uses BF16. [Ampere and newer](https://docs.nvidia.com/cuda/archive/12.9.1/cuda-c-programming-guide/index.html#compute-capability-8-x) support native BF16 matrix math. Check the [NVIDIA GPU table](https://developer.nvidia.com/cuda/gpus) for each card.
- The downloaded tensors contain about 2.05 GiB of BF16 acoustic weights, 0.17 GiB of FP32 vocoder weights and 0.002 GiB of voice data. That totals 2.22 GiB before attention caches, intermediate tensors, CUDA libraries and allocator overhead. The PyTorch fallback uses FP32 on GPUs without native BF16, bringing weights alone to roughly 4.28 GiB.
- **Planning estimate** — Test an RTX 3050 6 GB or newer first. A 4 GB Ampere card is an experiment for short streaming requests. Aim for 8 GB or more for headroom with longer requests, four takes or other GPU apps. These sizes assume speech synthesis alone.

For measurements, close unrelated GPU workloads and use the default GPU with no device remapping. The runner samples total board usage on GPU 0 with nvidia-smi every 100 ms when available. The observed increase includes other processes and can miss brief allocations. MLX peak and PyTorch allocated/reserved peaks are separate cumulative allocator counters. Compare both in metrics.json. A 5090 can show workload size and throughput, but validating a smaller card requires repeating the test on that card, including longer prompts and the required quality mode.

## Credits

Caramel-2 is developed by [Cloudy](https://cloudy.so). The original model and [PyTorch port](https://github.com/sanjeevafk/caramel-2-torch) retain their upstream [Apache 2.0 license](https://github.com/naklecha/caramel-2/blob/main/LICENSE) and [NOTICE](https://github.com/naklecha/caramel-2/blob/main/NOTICE). This repository downloads them on demand and excludes engine files, weights and test audio from Git.
