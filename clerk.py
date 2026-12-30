"""The clerk: books the job while the agent goes on talking.

Booking takes time. If the LLM that talks did it, the caller would hear silence meanwhile. So a second request
to the same LLM listens in, and fills in a form after everything the caller says. Once the form is complete, code
books the job and looks for a technician, and the clerk gives the agent a note about it.
"""

import asyncio
import json
import re
from difflib import SequenceMatcher

from openai import AsyncOpenAI

import config

llm = AsyncOpenAI(base_url=config.LLM_URL, api_key="local")

INSTRUCTIONS = """\
You listen in on a phone call about water damage and fill in a form.
- Use null for anything the caller has not said yet.
- name: first and last name.
- address: house number and street. If they give two, take the last one.
- phone: every digit they said, in order. "Double five" means 55.
- problem: what happened, in a few words.
- If they correct something, use the new version."""

FIELDS = ["name", "address", "phone", "problem"]
FORM = {  # The LLM server makes sure that the answer has exactly this shape.
    "type": "object",
    "properties": {field: {"type": ["string", "null"]} for field in FIELDS},
    "required": FIELDS,
}


async def fill_in_form(conversation: list[str]) -> dict:
    answer = await llm.chat.completions.create(
        model="local",
        temperature=0,
        messages=[
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": "\n".join(conversation)},
        ],
        response_format={"type": "json_schema", "json_schema": {"name": "form", "schema": FORM}},
    )
    form = json.loads(answer.choices[0].message.content)

    # Plain code for two things that a small LLM gets wrong. A phone number has at least ten digits.
    form["phone"] = whole_number(form["phone"])
    # And a name that they spelled out is written that way: "Anita Ramon, that's R A M A N" is Anita Raman.
    spelled = re.findall(r"\b(?:[A-Z][ ,.-]+){2,}[A-Z]\b", " ".join(conversation))
    if spelled and form["name"]:
        word = re.sub(r"[^A-Z]", "", spelled[-1]).title()
        most_like_it = max(form["name"].split(), key=lambda part: SequenceMatcher(None, part, word).ratio())
        form["name"] = form["name"].replace(most_like_it, word)
    return form


def whole_number(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    return digits if len(digits) >= 10 else None


# ---------- The company's systems. These two only pretend, and take as long as real ones might. ----------


async def create_job(form: dict) -> str:
    await asyncio.sleep(1.5)
    return "J-1042"


async def find_technician(job: str) -> str:
    await asyncio.sleep(15)  # they are phoned one by one until somebody accepts
    return "Dana"


# ---------- The clerk ----------


class Clerk:
    def __init__(self, settings: dict, show, tell):
        self.settings = settings
        self.show = show  # puts the form on the page
        self.tell = tell  # gives the agent a note to pass on
        self.conversation = []
        self.task = None  # what it is doing right now
        self.has_booked = False

    def heard(self, who: str, said: str):
        """Call this after everything that is said. It returns at once, and the work goes on in the background."""
        self.conversation.append(f"{who}: {said}")
        if self.settings["clerk"] and not self.has_booked:
            if self.task:
                self.task.cancel()  # there is more to read now
            self.task = asyncio.create_task(self.update_form())

    async def update_form(self):
        form = await fill_in_form(self.conversation)
        await self.show(form, "")
        missing = [field for field in FIELDS if not form[field]]
        if not missing:
            await self.book(form)
            return
        # The agent asks for the next thing by itself. If nothing has been said for this long, it believes that
        # it has everything.
        await asyncio.sleep(10)
        await self.tell(f"We still need the caller's {missing[0]}. Ask for it.")

    async def book(self, form: dict) -> str:
        """With the clerk switched off, the LLM calls this itself, and reads the answer before it goes on."""
        if not whole_number(form["phone"]):
            return "Not booked: that is only a part of the phone number. Ask for the rest."
        self.has_booked = True
        await self.show(form, "booking the job")
        job = await create_job(form)
        await self.show(form, f"job {job}, looking for a technician")
        self.task = asyncio.create_task(self.find_technician(form, job))
        return "Booked. We are now phoning technicians. Nobody has accepted yet."

    async def find_technician(self, form: dict, job: str):
        name = await find_technician(job)
        await self.show(form, f"job {job}, {name} arrives in 45 minutes")
        # Callers often talk over the news. So say it until they have really heard it.
        while not any(name in line for line in self.conversation):
            await self.tell(f"The technician is {name}, who arrives in 45 minutes. Tell the caller now.")
            await asyncio.sleep(5)
