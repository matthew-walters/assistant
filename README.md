# Winston

A push-to-talk menu bar assistant for Apple Silicon Macs. Launch `Winston.app` in this folder or use `make run`. The bird icon toggles the panel.

## Talk

Hold Control–Option–Space or the microphone button while you speak, then release. Allow microphone access on the first use and hold again. Recording stops after one minute. You can also type and press Return. Press Stop or Escape to interrupt. The speaker icon mutes replies. The sliders open voice selection, an optional search area and Quit.

Try “Which sushi places near me are open now?” and follow up with “Which one closes latest?” Set a neighborhood in preferences or include it in the question. Winston has no GPS integration. Check the source links for details.

## Code

Choose project to give Codex workspace write access to a trusted directory. Review the voice transcript and press Return to send it. Codex can run commands and change files there without further prompts. Requests requiring elevated approval are declined. Stopping work doesn't roll back edits. Leave project returns to general questions. Changing folders or clicking Compose starts a new chat.

## Local setup

Keep the built app beside the source and virtual environment. The app uses SwiftUI, Apple Silicon, Python 3.12, MLX, Whisper small.en and [Caramel-2 by Cloudy](https://github.com/naklecha/caramel-2). It expects the Codex CLI in ~/.local/bin, /opt/homebrew/bin or /usr/local/bin. Run `codex login` and sign in with your own ChatGPT account with Codex access. Your plan's usage limits apply.

With Command Line Tools, git and uv installed, run `make setup` to prepare dependencies and build. This reuses or downloads Caramel in ../caramel-2 and downloads Whisper into .models. Quit Winston before rebuilding, then use `make run`. Run `make test` for offline checks. `make live` uses your subscription, generates test audio under .build and tests editing a temporary project.

Speech recognition and synthesis run locally. The microphone records to a temporary WAV deleted after capture. Text, including the search area if set for general questions, goes to Codex. Codex can use web search and, in project mode, project context. Winston requests ephemeral Codex threads and keeps the visible transcript in memory. Interrupting an active Codex request ends that thread. Preferences persist in macOS defaults.

## NVIDIA speech test

For Ubuntu, WSL2 or Windows, follow the [standalone Caramel-2 GPU instructions](nvidia/README.md). The test uses the same model as Winston and records speech latency and memory usage without launching the Mac app.

## License

Winston is licensed under the [Apache License, Version 2.0](LICENSE). Separately downloaded models and dependencies retain their own licenses. See [NOTICE](NOTICE) for third-party credits.
