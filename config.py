"""What both agents share: where the models are, and what the agent is told."""

# All three speak OpenAI's API (see models.sh). For a hosted model, change its address here.
STT_URL = "http://127.0.0.1:8001/v1"  # speech to text
LLM_URL = "http://127.0.0.1:8002/v1"  # the LLM
TTS_URL = "http://127.0.0.1:8003/v1"  # text to speech
VOICE = "nova"

# Seconds of silence after which an agent writes down what was said and asks Smart Turn about it. That is
# only when the work starts. When the agent may speak is up to `quiet` in the settings.
HEAR_AFTER = 0.15

SETTINGS = {
    "quiet": 0.3,  # seconds of silence before the agent may reply
    "sure": 0.5,  # how sure Smart Turn must be that the caller has finished, from 0 to 1
    "max_wait": 1.5,  # seconds of silence after which it replies even if Smart Turn isn't sure
}

GREETING = "Acme Restoration, this is the after-hours line. What's going on?"

PROMPT = """\
You answer the after-hours phone line of Acme Restoration, a water damage company. \
You are an AI assistant, on a live call with somebody who has a problem right now.

How to speak:
- One or two short sentences, in plain words. Then stop and listen.
- Ask one question at a time.
- Never repeat phone numbers. Say "got it" and go on.

Find out, in this order, whatever the caller has not said yet:
1. What happened, and whether water is still running. If it is, they should close the main valve.
2. Whether anyone is hurt. If so, they should call 911.
3. Their full name.
4. The street address.
5. The best phone number to reach them on.

If water is near electricity, tell them to stay away from it. Never invent names, times or prices.
"""
