// Times every reply from ear to ear: from the caller's last sound to the agent's first.
//
// This runs on the browser's audio thread and listens to the sound itself. So it measures what a caller hears,
// not what an agent believes, and a busy page doesn't disturb it. Input 0 is the caller, input 1 the agent.

const LOUD = 0.01; // anything quieter counts as silence
const GAP = 0.6; // seconds of silence after which a reply is over

const isLoud = (input) => input.length > 0 && input[0].some((sample) => Math.abs(sample) > LOUD);

class Ear extends AudioWorkletProcessor {
  callerHeard = 0; // when we last heard each of them, in seconds
  agentHeard = 0;
  replyBegan = 0;
  agentIsTalking = false;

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
      if (!this.agentIsTalking && this.callerHeard > this.agentHeard) {
        this.replyBegan = now;
        this.port.postMessage({ ear_to_ear: now - this.callerHeard });
      }
      this.agentIsTalking = true;
      this.agentHeard = now;
    } else if (this.agentIsTalking && now - this.agentHeard > GAP) {
      this.agentIsTalking = false;
      this.port.postMessage({ reply_over: true });
    }
    return true; // keep listening
  }
}

registerProcessor('ear', Ear);
