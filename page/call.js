// The caller's side of a call: joins the LiveKit room, sends the microphone and plays the agent.

import { Room } from 'https://cdn.jsdelivr.net/npm/livekit-client@2.26.3/dist/livekit-client.esm.mjs';

const $ = (id) => document.getElementById(id);
const post = async (address, data) =>
  (await fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })).json();
let room;

async function call() {
  $('talk').disabled = true;
  const agent = document.querySelector('[name=agent]:checked').value;
  const { url, token } = await post('/call', { agent });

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
