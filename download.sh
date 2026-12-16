#!/bin/sh
set -eu
cd "$(dirname "$0")"
export HF_HOME="$PWD/.models/cache"
if [ ! -e ../caramel-2 ]; then
    git clone https://github.com/naklecha/caramel-2.git ../caramel-2
    git -C ../caramel-2 checkout --detach f44268ee688ffb1d857c65905e0e35a5e5dd30f8
fi
test -f ../caramel-2/caramel.py || { echo "Expected Caramel source in ../caramel-2" >&2; exit 1; }
for file in config.json tokenizer.json model.safetensors vocoder.safetensors voices.safetensors; do
    if [ ! -s "../caramel-2/weights/$file" ]; then
        .venv/bin/hf download naklecha/caramel-2 "$file" --local-dir ../caramel-2/weights
    fi
done
if [ ! -s .models/whisper/weights.npz ] || [ ! -s .models/whisper/config.json ]; then
    .venv/bin/hf download mlx-community/whisper-small.en-mlx config.json weights.npz --revision 52a88bf6e98b114a210c21bb83e22d6e1505cb73 --local-dir .models/whisper
fi
