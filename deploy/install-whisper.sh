#!/bin/bash
# Build whisper.cpp for the Shows page: the System page's Install button runs this, or run it with
# sudo. The build and model go in models/, which git ignores, so updates leave them alone.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TAG=v1.7.6
COMMIT=a8d002cfd879315632a579e73f0148d06959de36
MODEL_SHA1=137c40403d78fd54d454da0f9bd998f78703390c
OWNER=$(stat -c %U "$ROOT")
as_owner() { if [ "$(id -un)" = "$OWNER" ]; then "$@"; else runuser -u "$OWNER" -- "$@"; fi; }
need=""
for t in cmake g++ make git ffmpeg curl; do command -v "$t" >/dev/null || need="$need $t"; done
if [ -n "$need" ]; then
    apt-get update -qq
    apt-get install -y -qq cmake g++ make git ffmpeg curl
fi
DEST="$ROOT/models"
as_owner mkdir -p "$DEST"
SRC=$(as_owner mktemp -d)
trap 'rm -rf "$SRC"' EXIT
as_owner git clone -q --depth 1 --branch "$TAG" https://github.com/ggml-org/whisper.cpp.git "$SRC/w"
[ "$(as_owner git -C "$SRC/w" rev-parse HEAD)" = "$COMMIT" ] || { echo "whisper.cpp $TAG is not the commit this script expects" >&2; exit 1; }
as_owner cmake -S "$SRC/w" -B "$SRC/b" -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF -DBUILD_SHARED_LIBS=OFF >/dev/null
as_owner cmake --build "$SRC/b" -j"$(nproc)" --target whisper-cli >/dev/null
as_owner cp "$SRC/b/bin/whisper-cli" "$DEST/whisper-cli"
if ! echo "$MODEL_SHA1  $DEST/ggml-base.en.bin" | sha1sum -c --status 2>/dev/null; then
    as_owner curl -fsSL -o "$DEST/ggml-base.en.bin" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin
    echo "$MODEL_SHA1  $DEST/ggml-base.en.bin" | sha1sum -c --status
fi
echo "whisper.cpp $TAG ready in $DEST"
