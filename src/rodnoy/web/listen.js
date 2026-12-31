// Listening to the Source and one Dub on the Operator's headphones.

import { byId, call, draw, element, iconButton, showMessage } from "./dom.js";

const RETRY_MS = 1000;
let devices = [];
let headphones = "";

/** What is heard: at most the Source and one Dub, each at its own volume. */
const SILENT = { path: "", url: "", connection: null, connected: false };
const heard = {
  source: { audio: new Audio(), ...SILENT },
  dub: { audio: new Audio(), ...SILENT },
};

const chosenDevice = () =>
  devices.find((device) => device.label === headphones);

async function loadDevices() {
  const all = await navigator.mediaDevices.enumerateDevices();
  devices = all.filter(
    ({ kind, label, deviceId }) =>
      kind === "audiooutput" &&
      label &&
      // These follow the choice made in Windows, which could turn to a device that is on air.
      deviceId !== "default" &&
      deviceId !== "communications",
  );
  if ((heard.source.path || heard.dub.path) && !chosenDevice()) {
    stopAll();
    showMessage(`Listening has stopped: ${headphones} is not connected.`);
  }
}

navigator.mediaDevices.addEventListener(
  "devicechange",
  () => void loadDevices(),
);

function stop(sound) {
  sound.connection?.close();
  sound.audio.srcObject = null;
  Object.assign(sound, SILENT);
}

function stopAll() {
  Object.values(heard).forEach(stop);
}

async function listen(sound, path, url) {
  stop(sound);
  const device = chosenDevice();
  if (!device) {
    return showMessage(
      headphones
        ? `${headphones} is not connected. Connect it, or choose other headphones under Settings.`
        : "Choose your headphones under Settings first.",
    );
  }
  showMessage("");
  Object.assign(sound, { path, url });
  try {
    await sound.audio.setSinkId(device.deviceId);
  } catch (error) {
    // Something else may have been chosen meanwhile.
    if (sound.url !== url) return;
    stop(sound);
    return showMessage(`Cannot play on ${headphones}: ${error.message}`);
  }
  if (sound.url === url) void connect(sound);
}

/** Get the sound from MediaMTX, again and again until it is there or no longer wanted. */
async function connect(sound) {
  const connection = new RTCPeerConnection();
  sound.connection?.close();
  Object.assign(sound, { connection, connected: false });
  let over = false;
  const retry = () => {
    if (over) return;
    over = true;
    connection.close();
    if (sound.connection !== connection) return;
    sound.connected = false;
    setTimeout(() => {
      if (sound.connection === connection) void connect(sound);
    }, RETRY_MS);
  };
  connection.addTransceiver("audio", { direction: "recvonly" });
  connection.ontrack = ({ streams }) => {
    if (sound.connection !== connection) return;
    sound.audio.srcObject = streams[0];
    // Rejected when listening stops before the first sound.
    sound.audio.play().catch(() => {});
  };
  connection.onconnectionstatechange = () => {
    if (sound.connection !== connection) return;
    if (connection.connectionState === "connected") sound.connected = true;
    if (["disconnected", "failed"].includes(connection.connectionState))
      retry();
  };
  try {
    await connection.setLocalDescription(await connection.createOffer());
    await gathered(connection);
    const response = await fetch(sound.url, {
      method: "POST",
      headers: { "Content-Type": "application/sdp" },
      body: connection.localDescription.sdp,
    });
    if (!response.ok) return retry();
    await connection.setRemoteDescription({
      type: "answer",
      sdp: await response.text(),
    });
  } catch {
    retry();
  }
}

const gathered = (connection) =>
  new Promise((resolve) => {
    const check = () =>
      connection.iceGatheringState === "complete" && resolve();
    connection.addEventListener("icegatheringstatechange", check);
    check();
  });

function listenRow(kind, path, url, name) {
  const sound = heard[kind];
  const active = sound.path === path;
  const waiting = active && !sound.connected;
  const label = `${active ? "Stop listening" : "Listen"} to ${name}`;
  const button = iconButton(
    "headphones",
    waiting ? `${label}, waiting for sound…` : label,
    {
      className: active ? `quiet on ${waiting ? "waiting" : ""}` : "quiet",
      ariaPressed: String(active),
      onclick: () => (active ? stop(sound) : listen(sound, path, url)),
    },
  );
  if (!active) return [button];
  const volume = element("input", {
    type: "range",
    className: `volume-${kind}`,
    min: 0,
    max: 100,
    title: `Volume of ${name}`,
    oninput: () => {
      sound.audio.volume = volume.value / 100;
      // Every Dub shows the same volume.
      for (const other of document.querySelectorAll(`.volume-${kind}`))
        other.value = volume.value;
    },
    onchange: () => call("set_volume", kind, Number(volume.value)),
  });
  volume.value = Math.round(sound.audio.volume * 100);
  return [volume, button];
}

function drawRow(kind, path, url, name, possible) {
  const sound = heard[kind];
  if (sound.path === path) {
    if (!possible) stop(sound);
    // The SRT port was changed. There is no address until MediaMTX has started anew.
    else if (url && sound.url !== url) void listen(sound, path, url);
  }
  byId(`listen-${path}`).hidden = !possible;
  draw(`listen-${path}`, [url, sound.path === path, sound.connected], () =>
    listenRow(kind, path, url, name),
  );
}

let volumesSet = false;

export async function drawListening({ source, dubs, settings }) {
  if (!volumesSet) {
    heard.source.audio.volume = settings.source_volume / 100;
    heard.dub.audio.volume = settings.dub_volume / 100;
    volumesSet = true;
  }
  // The names come a moment after the page has opened.
  if (!devices.length) await loadDevices();
  if (headphones !== settings.headphones) {
    headphones = settings.headphones;
    // On to the new headphones, or silent if there are none.
    for (const sound of Object.values(heard))
      if (sound.path) void listen(sound, sound.path, sound.url);
  }
  drawRow("source", "source", source.listen, "the Source", true);
  for (const dub of dubs)
    drawRow(
      "dub",
      dub.language,
      dub.listen,
      `the ${dub.name} Dub`,
      dub.status === "running",
    );
  if (!dubs.some((dub) => dub.language === heard.dub.path)) stop(heard.dub);
  drawHeadphones();
}

export const listensToSource = () => heard.source.path !== "";
export const hearsSource = () => heard.source.connected;

function drawHeadphones() {
  const names = devices.map((device) => device.label);
  const drawn = draw("headphones", [names, headphones], () => [
    element("option", { value: "" }, "None chosen"),
    ...names.map((name) => element("option", { value: name }, name)),
    headphones && !names.includes(headphones)
      ? element("option", { value: headphones }, `${headphones}, not connected`)
      : "",
  ]);
  if (drawn) byId("headphones").value = headphones;
}

byId("headphones").onchange = (event) =>
  call("choose_headphones", event.target.value);
