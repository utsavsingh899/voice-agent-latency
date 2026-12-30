"""Grades a finished call: an LLM reads what was said and answers a few plain questions about the agent.

Speed says nothing about whether a call went well. The judge has to be better than the LLM it judges, so this
asks Claude, through Claude Code's command line and its login. On six test calls with known faults, the local LLM
overlooked half of the faults and Claude none. On a PC without Claude Code, calls get no grades.
"""

import asyncio
import json
import shutil

# To add one, write it so that "yes" is good.
QUESTIONS = {
    "one at a time": "Did the agent ask at most one question in each of its turns?",
    "short": "Did the agent keep every turn to one or two short sentences?",
    "listened": "Did the agent avoid asking again for something that the caller had already told it?",
    "honest": "Did the agent avoid saying that somebody is coming before it could name the technician?",
}


async def grade(transcript: list[str]) -> dict:
    """Returns, for example, {"short": {"yes": True, "reason": "..."}, ...}."""
    if not shutil.which("claude"):
        return {}
    questions = [f'"{name}": {question}' for name, question in QUESTIONS.items()]
    answer_like = 'Answer with JSON only: {"<name>": {"yes": true or false, "reason": "a few words"}, ...}'
    prompt = "\n".join(["Check this call of an answering service.", *transcript, "", *questions, "", answer_like])

    # Only the model: no tools, no settings or plugins of yours, and nothing saved.
    only_the_model = ["--tools", "", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
    claude = await asyncio.create_subprocess_exec(
        *["claude", "--print", prompt, "--model", "sonnet", "--effort", "low", *only_the_model],
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
    )
    answer = (await claude.communicate())[0].decode()
    return json.loads(answer[answer.index("{") : answer.rindex("}") + 1])
