"""The web server. It serves the page, and gives every call its own LiveKit room with an agent in it."""

import uuid

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from livekit import api

app = FastAPI()


@app.post("/call")
async def start_call():
    """Return the caller's ticket to a new room. LiveKit creates the room when they join."""
    room = f"call-{uuid.uuid4().hex[:6]}"
    # The key pair comes from the environment, see dev.sh.
    ticket = api.AccessToken().with_identity("caller").with_grants(api.VideoGrants(room_join=True, room=room))
    # The ticket also asks LiveKit's server to send our agent (livekit_agent.py) to the room.
    ticket = ticket.with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name="livekit")]))
    return {"id": room, "url": "ws://127.0.0.1:7880", "token": ticket.to_jwt()}


# Everything in page/ is served as it is. This comes last, because it answers any address.
app.mount("/", StaticFiles(directory="page", html=True))
