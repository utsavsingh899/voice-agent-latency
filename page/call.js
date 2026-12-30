// The caller's side of a call: joins the LiveKit room, sends the microphone and plays the agent.

import { Room } from 'https://cdn.jsdelivr.net/npm/livekit-client@2.26.3/dist/livekit-client.esm.mjs';

const $ = (id) => document.getElementById(id);
const post = async (address, data) =>
  (await fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })).json();
let room;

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
    room?.localParticipant.publishData(new TextEncoder().encode(JSON.stringify(settings)), { reliable: true });
  };
}

async function call() {
  $('talk').disabled = true;
  const agent = document.querySelector('[name=agent]:checked').value;
  const { url, token } = await post('/call', { agent, settings });

  room = new Room();
  room.on('trackSubscribed', (track) => document.body.append(track.attach())); // play whoever else is in the room
  room.on('disconnected', hangUp);
  await room.connect(url, token);
  await room.localParticipant.setMicrophoneEnabled(true);

  $('hangup').disabled = false;
  $('status').textContent = 'In a call.';
}

function hangUp() {
  room.removeAllListeners();
  room.disconnect();
  document.querySelectorAll('audio').forEach((player) => player.remove());
  $('talk').disabled = false;
  $('hangup').disabled = true;
  $('status').textContent = 'Not in a call.';
}

$('talk').onclick = call;
$('hangup').onclick = hangUp;
