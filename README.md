# Voice agent latency: LiveKit and Pipecat

One phone agent, built twice: on [LiveKit Agents](https://docs.livekit.io/agents/) and on [Pipecat](https://docs.pipecat.ai/). It answers the after-hours line of a water damage company, takes the caller's details, books a job and finds a technician, and keeps talking while it does.

The question behind it is how fast such an agent can reply, what that depends on, and which framework to use. Everything runs on one PC, the models included.

## Results

Seconds from the caller's last sound to the agent's first, measured in the browser ("ear to ear"). Each number is the median of one recorded call with 7 to 10 timed replies, on an NVIDIA RTX 4090.

| Caller | Settings | LiveKit | Pipecat |
|---|---|---|---|
| Karen, speaks clearly | Defaults | **0.67 s** | **0.63 s** |
| | The LLM starts only when the turn is over (`early_llm` off) | 0.79 s | 0.86 s |
| | A fixed wait instead of Smart Turn (`sure` 1, `max_wait` 0.7) | 0.97 s | 0.97 s |
| Marcus, pauses in mid-sentence | Defaults | 0.73 s, talked over 6 times | 0.68 s, 8 times |
| | `quiet` 0.6 | 0.84 s, 4 times | 0.89 s, 6 times |
| | `quiet` 0.5, `sure` 0.9 | 0.73 s, 2 times | 0.81 s, 3 times |

- **Both frameworks are equally fast.** Two calls with the same settings differ by about as much as these two columns do.
- **Knowing when the caller has finished matters most.** Almost half of the time is waiting for that. Smart Turn, a model that listens for it, saves 0.3 s a reply over a fixed wait of 0.7 s.
- **Speed alone means little.** Waiting less is the easy way to be faster, and then the agent talks over people who only paused. The LLM and the voice need about 0.45 s anyway, so a very short wait gains little. For callers like Marcus, `quiet` 0.5 with `sure` 0.9 is the better choice.
- **Paperwork must not hold up the conversation.** When the LLM booked the job itself, with a tool call, that reply took 2.8 s. Now a second LLM request does it in the background, and that reply takes 0.6 to 0.8 s like the others.

### Lost packets: it was the transport, not the framework

In an earlier version, LiveKit's agent sat behind LiveKit's server, and Pipecat's was connected directly to the browser. On a bad network Pipecat looked much worse. Behind the same server, that difference is gone. This is the same 26 seconds of speech, sent three times with 10% of the packets lost:

| Agent and connection | Words that changed, of 59 |
|---|---|
| LiveKit, LiveKit's server | 1, 0, 1 |
| Pipecat, LiveKit's server | 0, 0, 0 |
| Pipecat, directly to the browser (aiortc) | 6, 0, 7 |

The direct connection neither asked for lost packets again nor filled the gaps.

### LiveKit or Pipecat?

They are equally fast, so choose by what you have to build and run.

- **LiveKit** for an agent like this one. Handing calls to agents, starting the LLM early, waiting until nobody talks and going on after a cough are built in. With the Smart Turn code that each one needs, the agent took about 170 lines, and about 200 on Pipecat.
- **Pipecat** if you need to change the pipeline itself or use another connection. Every step is in plain sight and can be replaced. Smart Turn comes with it.

## Run it

You need Linux, an NVIDIA graphics card with about 11 GB of free memory, Podman with the [NVIDIA container toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/cdi-support.html), [uv](https://docs.astral.sh/uv/) and Chrome.

```bash
./models.sh   # downloads the models the first time (7 GB, and two server images), and starts them
./dev.sh      # LiveKit's server, the page and both agents
```

Then open http://127.0.0.1:8000, and the metrics in a second tab.

- **Call** uses your microphone. **Run** plays a recorded caller instead, which takes about a minute and a half for ten lines.
- The sliders also work during a call.
- Save a Python file, and the part that uses it restarts.

## How it works

```
Browser page ──WebRTC──> LiveKit server ──┬── LiveKit agent ──┐
                                          └── Pipecat agent ──┴── speech to text, LLM, voice (local)
```

Both agents sit behind the same LiveKit server and share the models, the prompt, the turn model and the clerk. Whatever differs between them comes from the framework.

| File | What it does |
|---|---|
| [livekit_agent.py](livekit_agent.py) | The agent on LiveKit |
| [pipecat_agent.py](pipecat_agent.py) | The agent on Pipecat |
| [smart_turn.py](smart_turn.py) | Smart Turn, the model that hears whether a caller has finished, for both |
| [clerk.py](clerk.py) | A second LLM request that fills in the form and books the job in the background |
| [grade.py](grade.py) | Has Claude grade each finished call, if Claude Code is installed. This sends the transcript to Anthropic. |
| [config.py](config.py) | The prompt, and where the models are |
| [web.py](web.py) | Serves the page, starts the calls and keeps the metrics |
| [page/ear.js](page/ear.js) | Measures every reply from the caller's last sound to the agent's first |
| [page/settings.json](page/settings.json) | The sliders |

The commits build it up one idea at a time.

## Limits

- These are few calls, one at a time, on one PC. A hosted model would add the way there and back.
- All 13 of Karen's bookings had the right name, address and phone number, but only 7 of Marcus's 10. When he is cut off, his address and number arrive in pieces, and the small LLM mixes them up. A real service should read the address back before it books.
- The job system and the search for a technician are only pretended.
