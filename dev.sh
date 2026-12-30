#!/usr/bin/env bash
# Starts everything except the models. Ctrl+C stops it all.
# Save a Python file, and the part that uses it restarts by itself.
cd "$(dirname "$0")"

# The key pair that LiveKit's server uses in --dev mode.
export LIVEKIT_URL=ws://127.0.0.1:7880 LIVEKIT_API_KEY=devkey LIVEKIT_API_SECRET=secret
export PYTHONWARNINGS=ignore  # or every call complains that the word "secret" is a short password
export LOGURU_LEVEL=WARNING  # Pipecat's log. DEBUG shows every step it takes
trap 'kill $(jobs -p) 2>/dev/null' EXIT

# LiveKit's server carries the sound between the browser and the agents.
podman run --rm --replace --name va-livekit --network host \
  docker.io/livekit/livekit-server:v1.14.1 --dev --bind 127.0.0.1 >/dev/null 2>&1 &

# The LiveKit agent. It waits for calls that LiveKit's server hands to it.
uv run watchfiles --filter python --sigint-timeout 1 "python livekit_agent.py" . &

# The web page, and the Pipecat agent, which runs inside this server.
curl -sf -o /dev/null http://127.0.0.1:8002/health || echo "The models are not running yet. Start them with ./models.sh"
echo "Open http://127.0.0.1:8000"
uv run uvicorn web:app --port 8000 --reload --log-level warning
