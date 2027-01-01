// Listening to the Source and one Dub on the Operator's headphones.

import { byId, call, draw, element, iconButton, showMessage } from "./dom.js";

const RETRY_MS = 1000;
let devices = [];
let headphones = "";

/** What is heard: at most the Source and one Dub, each at its own volume. */
const heard = { source: "", dub: "" };
const volumes = { source: 1, dub: 1 };
/**
 * The sound of the Source and each Dub that is live, by its path. All are received all the time,
 * and the ones not listened to are muted, so that listening starts at once.
 */
const lines = new Map();

/**
 * Lowers the Source while the Dub speaks, with the levels of vmix-master's Translator script, so
 * that listening to both sounds like the final mix. The times are for a Dub without a delay.
 */
const DUCK_MS = 50;
const duck = { timer: 0, db: 0, spokeAt: -Infinity };
let ducking = { ducking: false };
// Only measures: it plays on no device.
let meters = null;

const connectedTo = (path) => lines.get(path)?.connected ?? false;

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
  if (!chosenDevice()) {
    const listened = heard.source || heard.dub;
    stopAll();
    if (listened)
      showMessage(`Listening has stopped: ${headphones} is not connected.`);
  }
}

navigator.mediaDevices.addEventListener(
  "devicechange",
  () => void loadDevices(),
);

function closeLine(path) {
  const line = lines.get(path);
  if (!line) return;
  lines.delete(path);
  line.connection?.close();
  // So that an attempt under way does not connect again.
  line.connection = null;
  line.audio.srcObject = null;
}

function stopAll() {
  Object.assign(heard, { source: "", dub: "" });
  for (const path of lines.keys()) closeLine(path);
  setDucking();
}

/** Let through what is listened to, and only that. */
function setSound() {
  for (const line of lines.values()) {
    const ducked = line.kind === "source" && duck.timer;
    line.audio.volume =
      volumes[line.kind] * (ducked ? 10 ** (duck.db / 20) : 1);
    line.audio.muted = heard[line.kind] !== line.path;
  }
}

/** The Dub's highest peak just now, 0 to 1. */
function peak(line) {
  if (!line?.audio.srcObject) return 0;
  if (line.measured !== line.audio.srcObject) {
    meters ??= new AudioContext({ sinkId: { type: "none" } });
    line.measured = line.audio.srcObject;
    line.meter = meters.createAnalyser();
    meters.createMediaStreamSource(line.measured).connect(line.meter);
  }
  void meters.resume();
  const samples = new Float32Array(line.meter.fftSize);
  line.meter.getFloatTimeDomainData(samples);
  return samples.reduce((most, one) => Math.max(most, Math.abs(one)), 0);
}

/** Move the Source's level towards where it should be, `ms` after the last time. */
function fade(now, ms) {
  const { duck_reduced_db: reduced, duck_full_db: full } = ducking;
  const threshold = 10 ** (ducking.duck_threshold_db / 20);
  if (peak(lines.get(heard.dub)) > threshold) duck.spokeAt = now;
  const speaks = now - duck.spokeAt <= ducking.duck_silence_ms;
  const step =
    ((full - reduced) * ms) /
    Math.max(1, speaks ? ducking.duck_down_ms : ducking.duck_up_ms);
  const db = duck.db + (speaks ? -step : step);
  duck.db = Math.min(full, Math.max(reduced, db));
  setSound();
}

/** Start or stop ducking, by what is listened to now. */
function setDucking() {
  const wanted = ducking.ducking && heard.source && heard.dub;
  if (wanted && !duck.timer) {
    Object.assign(duck, { db: ducking.duck_full_db, spokeAt: -Infinity });
    let before = performance.now();
    duck.timer = setInterval(() => {
      const now = performance.now();
      fade(now, now - before);
      before = now;
    }, DUCK_MS);
  } else if (!wanted && duck.timer) {
    clearInterval(duck.timer);
    duck.timer = 0;
  }
  setSound();
}

const duckInputs = document.querySelectorAll("#ducking-settings input");

function showDucking() {
  byId("ducking").checked = ducking.ducking;
  byId("ducking-settings").hidden = !ducking.ducking;
  for (const input of duckInputs) input.value = ducking[input.name];
}

async function changeDucking(changes) {
  const { done } = await call("set_ducking", changes);
  // What was refused goes back to what is so.
  if (!done) showDucking();
}

function stop(kind) {
  heard[kind] = "";
  setDucking();
}

function listen(kind, path, url) {
  if (!chosenDevice())
    return showMessage(
      headphones
        ? `${headphones} is not connected. Connect it, or choose other headphones under Settings.`
        : "Choose your headphones under Settings first.",
    );
  showMessage("");
  heard[kind] = path;
  if (lines.get(path)?.failed) closeLine(path);
  if (!lines.has(path)) void openLine(kind, path, url);
  setDucking();
}

async function openLine(kind, path, url) {
  const line = {
    kind,
    path,
    url,
    audio: new Audio(),
    connection: null,
    connected: false,
    failed: false,
  };
  lines.set(path, line);
  setSound();
  try {
    await line.audio.setSinkId(chosenDevice().deviceId);
  } catch (error) {
    // It may have been closed meanwhile.
    if (lines.get(path) !== line) return;
    // It stays in the list without a connection, or each refresh would try again.
    line.failed = true;
    if (heard[kind] !== path) return;
    stop(kind);
    return showMessage(`Cannot play on ${headphones}: ${error.message}`);
  }
  if (lines.get(path) === line) void connect(line);
}

/** Get the sound from MediaMTX, again and again until it is there or no longer wanted. */
async function connect(line) {
  const connection = new RTCPeerConnection();
  line.connection?.close();
  Object.assign(line, { connection, connected: false });
  let over = false;
  const retry = () => {
    if (over) return;
    over = true;
    connection.close();
    if (line.connection !== connection) return;
    line.connected = false;
    setTimeout(() => {
      if (line.connection === connection) void connect(line);
    }, RETRY_MS);
  };
  connection.addTransceiver("audio", { direction: "recvonly" });
  connection.ontrack = ({ streams }) => {
    if (line.connection !== connection) return;
    line.audio.srcObject = streams[0];
    // Rejected when listening stops before the first sound.
    line.audio.play().catch(() => {});
  };
  connection.onconnectionstatechange = () => {
    if (line.connection !== connection) return;
    if (connection.connectionState === "connected") line.connected = true;
    if (["disconnected", "failed"].includes(connection.connectionState))
      retry();
  };
  try {
    await connection.setLocalDescription(await connection.createOffer());
    await gathered(connection);
    const response = await fetch(line.url, {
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
  const active = heard[kind] === path;
  const waiting = active && !connectedTo(path);
  const label = `${active ? "Stop listening" : "Listen"} to ${name}`;
  const button = iconButton(
    "headphones",
    waiting ? `${label}, waiting for sound…` : label,
    {
      className: active ? `quiet on ${waiting ? "waiting" : ""}` : "quiet",
      ariaPressed: String(active),
      onclick: () => (active ? stop(kind) : listen(kind, path, url)),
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
      volumes[kind] = volume.value / 100;
      setSound();
      // Every Dub shows the same volume.
      for (const other of document.querySelectorAll(`.volume-${kind}`))
        other.value = volume.value;
    },
    onchange: () => call("set_volume", kind, Number(volume.value)),
  });
  volume.value = Math.round(volumes[kind] * 100);
  return [volume, button];
}

function drawRow(kind, path, url, name, possible, live) {
  if (heard[kind] === path && !possible) stop(kind);
  const wanted = url && chosenDevice() && (live || heard[kind] === path);
  // The SRT port was changed. There is no address until MediaMTX has started anew.
  if (!wanted || lines.get(path)?.url !== url) closeLine(path);
  if (wanted && !lines.has(path)) void openLine(kind, path, url);
  byId(`listen-${path}`).hidden = !possible;
  draw(
    `listen-${path}`,
    [url, heard[kind] === path, heard[kind] === path && connectedTo(path)],
    () => listenRow(kind, path, url, name),
  );
}

let volumesSet = false;

export async function drawListening({ source, file, dubs, settings }) {
  if (!volumesSet) {
    volumes.source = settings.source_volume / 100;
    volumes.dub = settings.dub_volume / 100;
    volumesSet = true;
  }
  const names = ["ducking", ...[...duckInputs].map((input) => input.name)];
  if (names.some((name) => ducking[name] !== settings[name])) {
    ducking = Object.fromEntries(names.map((name) => [name, settings[name]]));
    showDucking();
    setDucking();
  }
  // The names come a moment after the page has opened.
  if (!devices.length) await loadDevices();
  if (headphones !== settings.headphones) {
    headphones = settings.headphones;
    // Opened again below on the new headphones, or silent if there are none.
    if (chosenDevice()) for (const path of lines.keys()) closeLine(path);
    else stopAll();
  }
  drawRow(
    "source",
    "source",
    source.listen,
    "the Source",
    true,
    source.live || file.playing,
  );
  for (const dub of dubs)
    drawRow(
      "dub",
      dub.language,
      dub.listen,
      `the ${dub.name} Dub`,
      dub.status === "running",
      dub.status === "running" && dub.live,
    );
  const languages = dubs.map((dub) => dub.language);
  if (!languages.includes(heard.dub)) stop("dub");
  for (const { kind, path } of lines.values())
    if (kind === "dub" && !languages.includes(path)) closeLine(path);
  drawHeadphones();
}

export const listensToSource = () => heard.source !== "";
export const hearsSource = () => heard.source !== "" && connectedTo("source");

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

byId("ducking").onchange = (event) =>
  changeDucking({ ducking: event.target.checked });
for (const input of duckInputs)
  input.onchange = () =>
    changeDucking({ [input.name]: Math.round(input.valueAsNumber) });
