"""The agent on LiveKit Agents.

LiveKit brings the whole conversation loop ready-made, as AgentSession. We say which models to use and
when the caller counts as finished. The session then runs every turn: speech to text -> LLM -> voice.
"""

import asyncio
import json
import logging

from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    ModelSettings,
    function_tool,
    inference,
    tokenize,
    tts,
)
from livekit.plugins import openai

import config
from clerk import Clerk
from smart_turn import SmartTurnForLiveKit

# Waits for calls. LiveKit's server hands it each one, and it answers every call in a process of its own.
# One process is kept ready, so the caller doesn't have to wait for it to start.
server = AgentServer(num_idle_processes=1)


class Receptionist(Agent):
    def __init__(self, smart_turn: SmartTurnForLiveKit, prompt: str, tools: list):
        super().__init__(instructions=prompt, tools=tools)
        self.smart_turn = smart_turn

    async def on_enter(self):
        """Runs once, when the agent joins the call."""
        self.session.say(config.GREETING)

    def stt_node(self, audio, model_settings):
        """LiveKit's hook around speech to text. It lets Smart Turn hear the caller on the way there."""
        return Agent.default.stt_node(self, self.smart_turn.listen(audio), model_settings)

    def llm_node(self, chat_ctx, tools, model_settings):
        """LiveKit's hook around the LLM. After an action, LiveKit asks for a reply with all actions switched off,
        and our LLM server fails at that. So this leaves them on."""
        return Agent.default.llm_node(self, chat_ctx, tools, ModelSettings())


@server.rtc_session(agent_name="livekit")
async def answer_call(ctx: JobContext):
    settings = json.loads(ctx.job.metadata)  # from the page's sliders
    smart_turn = SmartTurnForLiveKit(settings)
    voice = openai.TTS(
        base_url=config.TTS_URL, api_key="local", model="kokoro", voice=config.VOICE, response_format="pcm"
    )
    session = AgentSession(
        # The models. The key is not checked, because they run on this PC.
        stt=openai.STT(base_url=config.STT_URL, api_key="local", model="local"),
        llm=openai.LLM(base_url=config.LLM_URL, api_key="local", model="local"),
        # Speak each sentence as soon as it is written. By default, one under 20 letters waits for the next one,
        # and our replies often begin with "Got it."
        tts=tts.StreamAdapter(
            tts=voice,
            sentence_tokenizer=tokenize.blingfire.SentenceTokenizer(min_sentence_len=2, retain_format=True),
        ),
        # Hears whether anybody is speaking at all (voice activity detection). `prefix_padding_duration` is how
        # much earlier sound goes along with each sentence. With the default of 0.5 s, the last digit before a
        # short pause in a phone number was written down twice.
        vad=inference.VAD(
            model="silero", min_silence_duration=config.HEAR_AFTER, prefix_padding_duration=config.HEAR_AFTER
        ),
        turn_handling={
            "turn_detection": smart_turn,
            # The wait when Smart Turn is sure that the caller has finished, and when it isn't.
            "endpointing": {"min_delay": settings["quiet"], "max_delay": settings["max_wait"]},
            # Start the LLM and the voice while still waiting. Every pause in a long answer uses up a retry.
            "preemptive_generation": {"enabled": settings["early_llm"], "preemptive_tts": True, "max_retries": 50},
        },
    )

    def send(event: dict):
        """Tell the page something. It travels through the room, like the sound."""
        asyncio.create_task(ctx.room.local_participant.publish_data(json.dumps(event)))

    async def show(form: dict, status: str):
        send({"form": form, "status": status})

    async def tell(note: str):
        """Add a note to the conversation that the LLM sees, and have it say something about it."""
        await session.wait_for_idle()  # until nobody is talking
        history = agent.chat_ctx.copy()
        history.add_message(role="user", content=f"OFFICE: {note}")
        await agent.update_chat_ctx(history)
        session.generate_reply()

    clerk = Clerk(settings, show, tell)

    @function_tool
    async def book_job(name: str, address: str, phone: str, problem: str) -> str:
        """Book the job. Call this once, as soon as the caller has given all of these."""
        return await clerk.book({"name": name, "address": address, "phone": phone, "problem": problem})

    timing = {}  # of the current reply, in seconds

    @session.on("conversation_item_added")
    def on_message(event):
        """Runs after everything that is said. LiveKit attaches its own timing to each message."""
        message = event.item
        if message.type != "message":
            return
        if message.role == "user":
            send({"who": "caller", "said": message.text_content})
            clerk.heard("caller", message.text_content)
            timing["decide"] = message.metrics.get("end_of_turn_delay")
        else:
            if "e2e_latency" in message.metrics:  # not in the greeting, which answers nobody
                timing["framework"] = message.metrics["e2e_latency"]
                timing["llm"] = message.metrics.get("llm_node_ttft")
                timing["voice"] = message.metrics.get("tts_node_ttfb")
            send({"who": "agent", "said": message.text_content, **timing})
            clerk.heard("agent", message.text_content)
            timing.clear()
            smart_turn.sound.clear()  # whatever the caller says next is a new turn

    @ctx.room.on("data_received")
    def on_slider_moved(packet):
        settings.update(json.loads(packet.data))  # Smart Turn looks at these every time it is asked
        session.update_options(
            endpointing_opts={"min_delay": settings["quiet"], "max_delay": settings["max_wait"]}
        )
        session.options.preemptive_generation["enabled"] = settings["early_llm"]

    if settings["clerk"]:
        agent = Receptionist(smart_turn, config.PROMPT + config.WITH_CLERK, tools=[])
    else:
        agent = Receptionist(smart_turn, config.PROMPT + config.WITHOUT_CLERK, tools=[book_job])
    await session.start(agent=agent, room=ctx.room)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)  # INFO shows every step that LiveKit takes
    asyncio.run(server.run(devmode=True))
