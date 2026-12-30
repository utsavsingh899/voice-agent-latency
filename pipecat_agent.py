"""The agent on Pipecat.

Pipecat is a pipeline: sound and words travel through a row of steps, and we choose the steps and their
order. It has nothing that hands out calls, so web.py runs answer_call() for every call.
"""

import asyncio
import json
import os

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    LLMMessagesAppendFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    VADUserStartedSpeakingFrame,
)
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
from pipecat.services.llm_service import FunctionCallParams
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transports.livekit.transport import LiveKitParams, LiveKitTransport
from pipecat.turns.types import UserTurnSpeculation
from pipecat.turns.user_stop import (
    BaseUserTurnStopStrategy,
    SpeechTimeoutUserTurnStopStrategy,
    TurnAnalyzerUserTurnStopStrategy,
)
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

import config
from clerk import Clerk
from smart_turn import SmartTurn


class StartEarly(BaseUserTurnStopStrategy):
    """Has the LLM start as soon as the words are there, while the other rules are still deciding.

    Pipecat holds that reply back until the turn is over. Its own version of this rule needs a speech to text
    service that predicts the end of a turn. LiveKit does the same with a setting.
    """

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings
        self.has_started = False

    async def process_frame(self, frame):
        if isinstance(frame, (VADUserStartedSpeakingFrame, TranscriptionFrame)) and self.has_started:
            self.has_started = False
            await self.cancel_user_turn_speculation()  # they went on, so that reply is out of date
        if isinstance(frame, TranscriptionFrame):
            self.has_started = self.settings["early_llm"]
            if self.has_started:
                await self.start_user_turn_speculation(UserTurnSpeculation(text=""))
            # This rule has no opinion on whether the turn is over, so it always agrees.
            await self.report_user_turn_stopped(confirms_speculation=self.has_started)

    async def handle_user_turn_stopped(self):
        self.has_started = False


async def answer_call(room: str, token: str, settings: dict):
    # The same LiveKit server that the other agent uses. A "transport" is how the sound gets here.
    transport = LiveKitTransport(
        url=os.environ["LIVEKIT_URL"],
        token=token,
        room_name=room,
        params=LiveKitParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    # The models. The key is not checked, because they run on this PC.
    stt = OpenAISTTService(
        api_key="local", base_url=config.STT_URL, settings=OpenAISTTService.Settings(model="local")
    )
    llm = OpenAILLMService(
        api_key="local",
        base_url=config.LLM_URL,
        settings=OpenAILLMService.Settings(
            model="local",
            system_instruction=config.PROMPT + (config.WITH_CLERK if settings["clerk"] else config.WITHOUT_CLERK),
        ),
    )
    # Pipecat adds notes of its own, for example after a cough that cut the agent off. Our LLM server only takes
    # them as messages from the user.
    llm.supports_developer_role = False
    tts = OpenAITTSService(
        api_key="local",
        base_url=config.TTS_URL,
        settings=OpenAITTSService.Settings(model="kokoro", voice=config.VOICE),
    )

    async def book_job(params: FunctionCallParams, name: str, address: str, phone: str, problem: str):
        """Book the job. Call this once, as soon as the caller has given all of these."""
        form = {"name": name, "address": address, "phone": phone, "problem": problem}
        await params.result_callback(await clerk.book(form))

    # When has the caller finished? Once all of these rules agree. The voice detector (VAD) wakes them up after
    # HEAR_AFTER seconds of silence, so the second rule only waits for the rest of `quiet`.
    quiet = SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=settings["quiet"] - config.HEAR_AFTER)
    rules = [StartEarly(settings), TurnAnalyzerUserTurnStopStrategy(turn_analyzer=SmartTurn(settings)), quiet]
    # Two steps that write down the conversation for the LLM. The first one also applies the rules.
    caller, agent = LLMContextAggregatorPair(
        LLMContext(tools=[] if settings["clerk"] else [book_job]),
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=config.HEAR_AFTER)),
            user_turn_strategies=UserTurnStrategies(stop=rules),
        ),
    )
    stopwatch = UserBotLatencyObserver()  # watches the pipeline from outside and times every reply
    worker = PipelineWorker(
        Pipeline(
            [
                transport.input(),  # sound from the caller
                stt,
                caller,
                llm,
                tts,
                transport.output(),  # sound to the caller
                agent,  # comes last, so it only writes down what was really spoken
            ]
        ),
        observers=[stopwatch],
        enable_rtvi=False,  # Pipecat's own messages to web pages, which ours doesn't use
    )

    async def send(event: dict):
        """Tell the page something. It travels through the room, like the sound."""
        await transport.send_message(json.dumps(event))

    async def show(form: dict, status: str):
        await send({"form": form, "status": status})

    nobody_talks = asyncio.Event()  # LiveKit knows this by itself

    async def tell(note: str):
        """Add a note to the conversation that the LLM sees, and have it say something about it."""
        await nobody_talks.wait()
        message = {"role": "user", "content": f"OFFICE: {note}"}
        await worker.queue_frame(LLMMessagesAppendFrame([message], run_llm=True))

    clerk = Clerk(settings, show, tell)

    @caller.event_handler("on_user_turn_started")
    async def on_caller_starts(step, rule):
        nobody_talks.clear()  # until the agent has replied

    @caller.event_handler("on_user_turn_stopped")
    async def on_caller_finished(step, rule, message):
        await send({"who": "caller", "said": message.content})
        clerk.heard("caller", message.content)

    timing = {}  # of the current reply, in seconds

    @stopwatch.event_handler("on_latency_breakdown")
    async def on_agent_starts(stopwatch, took):
        if took.user_turn_secs is None:
            return  # the greeting, which answers nobody
        first_output = {part.processor.split("#")[0]: part.duration_secs for part in took.ttfb}
        timing["framework"] = took.total_secs
        timing["decide"] = took.user_turn_secs
        timing["llm"] = first_output.get("OpenAILLMService")
        timing["voice"] = first_output.get("OpenAITTSService")

    @agent.event_handler("on_assistant_turn_stopped")
    async def on_agent_finished(step, message):
        await send({"who": "agent", "said": message.content, **timing})
        timing.clear()
        clerk.heard("agent", message.content)
        if not message.interrupted:
            nobody_talks.set()

    @transport.event_handler("on_first_participant_joined")
    async def greet(transport, participant):
        await worker.queue_frame(TTSSpeakFrame(config.GREETING))

    @transport.event_handler("on_data_received")
    async def on_slider_moved(transport, data, sender):
        settings.update(json.loads(data))  # Smart Turn looks at these every time it is asked
        quiet._user_speech_timeout = settings["quiet"] - config.HEAR_AFTER  # there is no public way to change it

    @transport.event_handler("on_participant_left")
    async def hang_up(transport, participant, reason):
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()  # until the caller hangs up
    if clerk.task:
        clerk.task.cancel()
