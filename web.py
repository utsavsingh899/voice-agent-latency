"""The web server. It serves the page and gives every call its own LiveKit room."""

import uuid

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from livekit import api

app = FastAPI()


@app.post("/call")
async def start_call():
    """Open a room and return the caller's ticket to it. LiveKit creates the room when somebody joins."""
    room = f"call-{uuid.uuid4().hex[:6]}"
    # The key pair comes from the environment, see dev.sh.
    ticket = api.AccessToken().with_identity("caller").with_grants(api.VideoGrants(room_join=True, room=room))
    return {"id": room, "url": "ws://127.0.0.1:7880", "token": ticket.to_jwt()}


# Everything in page/ is served as it is. This comes last, because it answers any address.
app.mount("/", StaticFiles(directory="page", html=True))
