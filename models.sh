#!/usr/bin/env bash
# Starts the three local models and leaves them running. "./models.sh stop" stops them.
#
# Each one is a web server that speaks OpenAI's API, so both agents reach all three with the
# OpenAI client that their framework brings along. The addresses are in config.py.
set -euo pipefail
cd "$(dirname "$0")"

podman rm --force --time 2 va-stt va-llm va-tts >/dev/null 2>&1 || true
if [ "${1:-}" = stop ]; then exit; fi

download() { # repository on Hugging Face, file
  [ -f "models/$2" ] || curl -fL --create-dirs -o "models/$2" "https://huggingface.co/$1/resolve/main/$2"
}
download ggml-org/Qwen3-ASR-0.6B-GGUF Qwen3-ASR-0.6B-Q8_0.gguf
download ggml-org/Qwen3-ASR-0.6B-GGUF mmproj-Qwen3-ASR-0.6B-Q8_0.gguf
download unsloth/Qwen3.5-4B-GGUF Qwen3.5-4B-Q4_K_M.gguf

on_gpu="podman run --detach --device nvidia.com/gpu=all --volume $PWD/models:/models:ro"
llama="ghcr.io/ggml-org/llama.cpp:server-cuda-b13719 --host 0.0.0.0 --port 8080 --n-gpu-layers 99 --flash-attn on"

# Speech to text. It gets one sentence at a time and writes it down in about 0.04 s.
$on_gpu --name va-stt --publish 127.0.0.1:8001:8080 $llama \
  --model /models/Qwen3-ASR-0.6B-Q8_0.gguf --mmproj /models/mmproj-Qwen3-ASR-0.6B-Q8_0.gguf --ctx-size 8192

# The LLM. "reasoning off" because a caller would hear silence while it thinks.
# "parallel 4" lets it answer four requests at once: the agent talks while the clerk writes.
$on_gpu --name va-llm --publish 127.0.0.1:8002:8080 $llama \
  --model /models/Qwen3.5-4B-Q4_K_M.gguf --jinja --reasoning off --parallel 4 --ctx-size 16384

# The voice (Kokoro).
$on_gpu --name va-tts --publish 127.0.0.1:8003:8880 ghcr.io/remsky/kokoro-fastapi-gpu:v0.11.0

for port in 8001 8002 8003; do
  until curl -sf -o /dev/null "http://127.0.0.1:$port/health"; do sleep 0.5; done
done
echo "All three models are ready."
