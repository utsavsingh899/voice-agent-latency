// The caller's side of a call: joins the LiveKit room, sends the caller's sound, plays the agent and times it.

import { Room } from 'https://cdn.jsdelivr.net/npm/livekit-client@2.26.3/dist/livekit-client.esm.mjs';

const $ = (id) => document.getElementById(id);
const post = async (address, data) =>
  (await fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })).json();

let call; // the call in progress: { id, agent, room, audio, mouth, reply, form, booking }

// ---------- Settings ----------
// A slider for every number in settings.json and a switch for every yes or no. To add a setting, add it to
// that file and use it in the agents.

const settings = {};
for (const [name, setting] of Object.entries(await (await fetch('settings.json')).json())) {
  const { value, min, max, step, help } = setting;
  const isSwitch = typeof value === 'boolean';
  const row = document.createElement('label');
  row.innerHTML = `<b>${name}</b> <output>${value}</output><small>${help}</small>`;
  const input = Object.assign(document.createElement('input'), { type: isSwitch ? 'checkbox' : 'range', min, max, step });
  isSwitch ? (input.checked = value) : (input.value = value);
  row.children[0].after(input);
  $('settings').append(row);

  settings[name] = value;
  input.oninput = () => {
    settings[name] = isSwitch ? input.checked : input.valueAsNumber;
    row.querySelector('output').textContent = settings[name];
    // During a call, the agent hears about it at once.
    call?.room.localParticipant.publishData(new TextEncoder().encode(JSON.stringify(settings)), { reliable: true });
  };
}

// ---------- A call ----------

async function startCall() {
  $('talk').disabled = $('run').disabled = true;
  $('transcript').replaceChildren();
  $('form').textContent = '';
  const agent = document.querySelector('[name=agent]:checked').value;
  const { id, url, token } = await post('/call', { agent, settings });

  // Whatever the caller says goes into `mouth`. From there it goes to the room and to the ear (ear.js).
  const audio = new AudioContext();
  await audio.audioWorklet.addModule('ear.js');
  const ear = new AudioWorkletNode(audio, 'ear', { numberOfInputs: 2 });
  const mouth = audio.createGain();
  const toRoom = audio.createMediaStreamDestination();
  mouth.connect(toRoom);
  mouth.connect(ear, 0, 0);
  ear.port.onmessage = ({ data }) => onHeard(data);

  const room = new Room();
  room.on('trackSubscribed', (track) => {
    document.body.append(track.attach()); // plays the agent
    audio.createMediaStreamSource(new MediaStream([track.mediaStreamTrack])).connect(ear, 0, 1);
  });
  room.on('dataReceived', (bytes) => onAgentEvent(JSON.parse(new TextDecoder().decode(bytes))));
  room.on('disconnected', hangUp);
  await room.connect(url, token);
  await room.localParticipant.publishTrack(toRoom.stream.getAudioTracks()[0], { source: 'microphone' });

  call = { id, agent, room, audio, mouth, reply: 0, booking: false };
  $('hangup').disabled = false;
  $('status').textContent = 'In a call.';
}

async function talk() {
  await startCall();
  call.microphone = await navigator.mediaDevices.getUserMedia({ audio: true }); // with echo cancellation
  call.audio.createMediaStreamSource(call.microphone).connect(call.mouth);
}

function hangUp() {
  if (!call) return;
  const { id, agent, room, audio, microphone, form } = call;
  const transcript = [...$('transcript').children].map((line) => `${line.className}: ${line.textContent}`);
  if (transcript.length > 2) post('/finished', { call: id, agent, reply: 0, settings, form, transcript });
  call = undefined;
  room.disconnect();
  audio.close();
  microphone?.getTracks().forEach((track) => track.stop());
  document.querySelectorAll('audio').forEach((player) => player.remove());
  $('talk').disabled = $('run').disabled = false;
  $('hangup').disabled = true;
  $('status').textContent = 'Not in a call.';
}

// ---------- A recorded caller instead of the microphone ----------
// Karen speaks clearly, which is best for comparing speed. Marcus pauses in the middle of his sentences, which
// shows how often an agent talks over people.

const LINES = ['opening', 'water', 'hurt', 'name', 'address', 'phone', 'where_valve', 'electricity', 'closing_it', 'bye'];

async function runLines() {
  const lines = LINES.slice(0, $('count').value);
  await startCall();
  await agentIsDone(); // the greeting
  for (const line of lines) {
    const file = await (await fetch(`caller/${$('caller').value}/${line}.flac`)).arrayBuffer();
    if (!call) return; // somebody hung up
    const sound = call.audio.createBufferSource();
    sound.buffer = await call.audio.decodeAudioData(file);
    sound.connect(call.mouth);
    sound.connect(call.audio.destination); // your speakers, so that you hear the caller too
    sound.start();
    await new Promise((done) => (sound.onended = done));
    await agentIsDone();
    if (!call) return;
  }
  hangUp();
}

// Resolves when the agent has finished speaking, or after 12 s in case it never says anything.
const agentIsDone = () =>
  new Promise((done) => {
    call.whenAgentIsDone = done;
    setTimeout(done, 12000);
  });

$('talk').onclick = talk;
$('run').onclick = runLines;
$('hangup').onclick = hangUp;

// ---------- What happens during a call ----------

// Add to what we know about the current reply. The server keeps it for the metrics page.
function save(facts) {
  post('/metrics', { call: call.id, agent: call.agent, reply: call.reply, booking: call.booking, settings, ...facts });
}

// From our own ear, about the sound.
function onHeard(data) {
  if (!call) return;
  if (data.agent_is_done) return call.whenAgentIsDone?.();
  if (data.ear_to_ear !== undefined) {
    call.reply += 1;
    $('status').textContent = `Last reply after ${data.ear_to_ear.toFixed(2)} s.`;
  }
  save(data);
}

// From the agent: the clerk's form, or what was just said and how long the agent thinks that its reply took.
function onAgentEvent({ form, status, who, said, ...timing }) {
  if (!call) return;
  if (form) {
    call.form = form;
    call.booking = /booking|looking/.test(status);
    $('form').textContent = Object.entries({ ...form, status }).map(([field, value]) => `${field}: ${value || '-'}`).join('\n');
    return;
  }
  const line = document.createElement('p');
  line.className = who;
  line.textContent = said;
  $('transcript').append(line);
  if (timing.framework) save(timing);
}
