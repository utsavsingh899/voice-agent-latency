// Times every reply from ear to ear: from the caller's last sound to the agent's first.
//
// This runs on the browser's audio thread and listens to the sound itself. So it measures what a caller hears,
// not what an agent believes, and a busy page doesn't disturb it. Input 0 is the caller, input 1 the agent.

const LOUD = 0.01; // anything quieter counts as silence
const PAUSE = 1.2; // seconds of silence after which the agent has finished speaking

const isLoud = (input) => input.length > 0 && input[0].some((sample) => Math.abs(sample) > LOUD);

class Ear extends AudioWorkletProcessor {
  callerHeard = 0; // when we last heard each of them, in seconds
  agentHeard = 0;
  replyBegan = 0;
  agentIsDone = true;

  // The browser calls this about 370 times a second, each time with the next 128 samples.
  process([caller, agent]) {
    const now = currentTime;

    if (isLoud(caller)) {
      this.callerHeard = now;
      if (now - this.replyBegan < 1) {
        this.port.postMessage({ talked_over: true }); // the agent began, but the caller wasn't finished
        this.replyBegan = 0;
      }
    }

    if (isLoud(agent)) {
      // It is a new reply, and not just the next word, if the caller has spoken in between.
      if (this.callerHeard > this.agentHeard && now - this.agentHeard > 0.3) {
        this.replyBegan = now;
        this.port.postMessage({ ear_to_ear: now - this.callerHeard });
      }
      this.agentHeard = now;
      this.agentIsDone = false;
    } else if (!this.agentIsDone && now - this.agentHeard > PAUSE) {
      this.agentIsDone = true;
      this.port.postMessage({ agent_is_done: true });
    }
    return true; // keep listening
  }
}

registerProcessor('ear', Ear);
