"""The agent on LiveKit Agents.

LiveKit brings the whole conversation loop ready-made, as AgentSession. We say which models to use and
when the caller counts as finished. The session then runs every turn: speech to text -> LLM -> voice.
"""

import asyncio
import logging

from livekit.agents import Agent, AgentServer, AgentSession, JobContext, inference
from livekit.plugins import openai

import config

# Waits for calls. LiveKit's server hands it each one, and it answers every call in a process of its own.
# One process is kept ready, so the caller doesn't have to wait for it to start.
server = AgentServer(num_idle_processes=1)


class Receptionist(Agent):
    def __init__(self):
        super().__init__(instructions=config.PROMPT)

    async def on_enter(self):
        """Runs once, when the agent joins the call."""
        self.session.say(config.GREETING)


@server.rtc_session(agent_name="livekit")
async def answer_call(ctx: JobContext):
    session = AgentSession(
        # The models. The key is not checked, because they run on this PC.
        stt=openai.STT(base_url=config.STT_URL, api_key="local", model="local"),
        llm=openai.LLM(base_url=config.LLM_URL, api_key="local", model="local"),
        tts=openai.TTS(
            base_url=config.TTS_URL, api_key="local", model="kokoro", voice=config.VOICE, response_format="pcm"
        ),
        # Hears whether anybody is speaking at all (voice activity detection).
        vad=inference.VAD(model="silero"),
        # The caller has finished after 0.7 s of silence.
        turn_handling={"turn_detection": "vad", "endpointing": {"min_delay": 0.7, "max_delay": 0.7}},
    )
    await session.start(agent=Receptionist(), room=ctx.room)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)  # INFO shows every step that LiveKit takes
    asyncio.run(server.run(devmode=True))
