"""Smart Turn, for both agents.

It is an open model from the makers of Pipecat. It listens to how somebody sounds, and judges whether they
have finished or are only pausing. A fixed wait can't tell the difference: it is either slow or rude.
"""

import asyncio

import numpy as np
from livekit import rtc
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3

import config

RATE = 16000  # samples a second, as the model expects
SECONDS = 8  # how far back it listens


class SmartTurn(LocalSmartTurnAnalyzerV3):
    """For Pipecat, which has it built in. This only adds our settings."""

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings

    def append_audio(self, buffer, is_speech):
        # Gets every bit of sound. After `max_wait` of silence the turn is over, whatever the model thinks.
        self._stop_ms = (self.settings["max_wait"] - config.HEAR_AFTER) * 1000
        return super().append_audio(buffer, is_speech)

    def _predict_endpoint(self, sound):
        answer = super()._predict_endpoint(sound)
        answer["prediction"] = int(answer["probability"] > self.settings["sure"])  # Pipecat always takes 0.5
        return answer


class SmartTurnForLiveKit:
    """For LiveKit, which takes any turn model but only shows it the words. So this one listens in as well."""

    model, provider = "smart-turn-v3", "pipecat"  # names for LiveKit's logs

    def __init__(self, settings: dict):
        self.settings = settings
        self.smart_turn = SmartTurn(settings)
        self.sound = bytearray()  # what the caller has said since the agent last spoke

    async def listen(self, frames):
        """Passes the caller's sound on to speech to text, and keeps a copy."""
        resampler = None
        async for frame in frames:
            resampler = resampler or rtc.AudioResampler(frame.sample_rate, RATE)
            for piece in resampler.push(frame):
                self.sound += bytes(piece.data)
            del self.sound[: -SECONDS * RATE * 2]  # a sample is 2 bytes
            yield frame

    async def predict_end_of_turn(self, chat_ctx, *, timeout=None) -> float:
        """LiveKit asks this in every pause. The answer goes from 0 (just pausing) to 1 (finished)."""
        sound = np.frombuffer(bytes(self.sound), np.int16).astype(np.float32) / 32768
        answer = await asyncio.to_thread(self.smart_turn._predict_endpoint, sound)
        return answer["probability"]

    async def unlikely_threshold(self, language) -> float:
        """Below this, LiveKit waits for `max_wait` instead of `quiet`."""
        return self.settings["sure"]

    async def supports_language(self, language) -> bool:
        return True
