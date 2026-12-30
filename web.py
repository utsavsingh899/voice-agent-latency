"""The web server. It serves the page, and gives every call its own LiveKit room with an agent in it."""

import asyncio
import json
import logging
import uuid

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from livekit import api
from pydantic import BaseModel

import pipecat_agent

logging.getLogger("livekit").setLevel(logging.ERROR)  # it warns about every detail of a connection
app = FastAPI()
calls = set()  # the Pipecat calls in progress. Python may drop a task that nothing refers to.


class NewCall(BaseModel):
    agent: str  # "livekit" or "pipecat"
    settings: dict  # where the sliders stand. The page can send new ones during the call.


def ticket(room: str, who: str):
    """What lets somebody into a room. The key pair comes from the environment, see dev.sh."""
    return api.AccessToken().with_identity(who).with_grants(api.VideoGrants(room_join=True, room=room))


@app.post("/call")
async def start_call(call: NewCall):
    """Send an agent to a new room, and return the caller's ticket to it."""
    room = f"{call.agent}-{uuid.uuid4().hex[:6]}"
    caller = ticket(room, "caller")
    if call.agent == "livekit":
        # LiveKit's server finds a free worker (livekit_agent.py) as soon as the caller joins.
        job = api.RoomAgentDispatch(agent_name="livekit", metadata=json.dumps(call.settings))
        caller = caller.with_room_config(api.RoomConfiguration(agents=[job]))
    else:
        # Pipecat has no such thing, so we start the agent ourselves.
        token = ticket(room, "agent").to_jwt()
        task = asyncio.create_task(pipecat_agent.answer_call(room, token, call.settings))
        calls.add(task)
        task.add_done_callback(calls.discard)
    return {"id": room, "url": "ws://127.0.0.1:7880", "token": caller.to_jwt()}


# Everything in page/ is served as it is. This comes last, because it answers any address.
app.mount("/", StaticFiles(directory="page", html=True))
