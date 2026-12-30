"""The agent on Pipecat.

Pipecat is a pipeline: sound and words travel through a row of steps, and we choose the steps and their
order. It has nothing that hands out calls, so web.py runs answer_call() for every call.
"""

import json
import os

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transports.livekit.transport import LiveKitParams, LiveKitTransport
from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy, TurnAnalyzerUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

import config
from smart_turn import SmartTurn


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
        settings=OpenAILLMService.Settings(model="local", system_instruction=config.PROMPT),
    )
    # Pipecat adds notes of its own, for example after a cough that cut the agent off. Our LLM server only takes
    # them as messages from the user.
    llm.supports_developer_role = False
    tts = OpenAITTSService(
        api_key="local",
        base_url=config.TTS_URL,
        settings=OpenAITTSService.Settings(model="kokoro", voice=config.VOICE),
    )
    # When has the caller finished? Once all of these rules agree. The voice detector (VAD) wakes them up after
    # HEAR_AFTER seconds of silence, so the second rule only waits for the rest of `quiet`.
    quiet = SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=settings["quiet"] - config.HEAR_AFTER)
    rules = [TurnAnalyzerUserTurnStopStrategy(turn_analyzer=SmartTurn(settings)), quiet]
    # Two steps that write down the conversation for the LLM. The first one also applies the rules.
    caller, agent = LLMContextAggregatorPair(
        LLMContext(),
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=config.HEAR_AFTER)),
            user_turn_strategies=UserTurnStrategies(stop=rules),
        ),
    )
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
        )
    )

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
    await runner.run()
