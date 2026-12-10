#!/usr/bin/env bash
# Downloads the three models into ./models (or $1) and checks their SHA-256. Skips files that are already valid.
set -euo pipefail
DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/models}"
mkdir -p "$DIR"

fetch() { # name url sha256
  local f="$DIR/$1"
  if [ -f "$f" ] && [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$3" ]; then
    echo "ok        $1"
    return
  fi
  echo "download  $1"
  curl -fL --retry 3 --progress-bar -o "$f.part" "$2"
  if [ "$(shasum -a 256 "$f.part" | cut -d' ' -f1)" != "$3" ]; then
    rm -f "$f.part"
    echo "checksum mismatch for $1 (upstream file changed?)" >&2
    exit 1
  fi
  mv "$f.part" "$f"
}

fetch face_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task \
  64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff
fetch selfie_multiclass_256x256.tflite \
  https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite \
  c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0
fetch lama_fp32.onnx \
  https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx \
  1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6
