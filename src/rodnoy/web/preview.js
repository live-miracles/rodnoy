// A small picture of the Source with its left and right levels.

import { byId } from "./dom.js";
import { soundOf } from "./listen.js";
import { FLOOR_DB, RANGES, meterPosition, nextPeak } from "./meter.js";
import { receive } from "./receive.js";

// Levels jump up at once and fall back at this rate, like a broadcast peak meter.
const RELEASE_DB_PER_SECOND = 20;
const CLIP_HOLD_MS = 2000;
const BAR_WIDTH = 5;

const box = byId("preview");
const video = byId("preview-video");
const canvas = byId("preview-meter");
const painter = canvas.getContext("2d");

let picture = null;
// Hidden until there is a picture, which a Source may not have.
video.onloadeddata = () => (video.hidden = false);
video.onemptied = () => (video.hidden = true);

const silent = () => ({
  level: FLOOR_DB,
  peak: { db: FLOOR_DB, heldUntil: 0 },
  clipUntil: 0,
});
let channels = [silent(), silent()];
// Only measures: it plays on no device.
let context = null;
let tap = null;
let frame = 0;
let before = 0;

/** The two analysers of `stream`, made anew when the stream is another one. */
function analysersOf(stream) {
  if (tap?.stream === stream) return tap.analysers;
  tap?.source.disconnect();
  tap = null;
  if (!stream) return [];
  context ??= new AudioContext({ sinkId: { type: "none" } });
  void context.resume();
  const source = context.createMediaStreamSource(stream);
  // Always two channels into the meter, or mono would read as one channel missing.
  const both = new GainNode(context, {
    channelCount: 2,
    channelCountMode: "explicit",
  });
  const splitter = context.createChannelSplitter(2);
  source.connect(both).connect(splitter);
  const analysers = [0, 1].map((channel) => {
    const analyser = context.createAnalyser();
    splitter.connect(analyser, channel);
    return analyser;
  });
  tap = { stream, source, analysers };
  return analysers;
}

function peakDb(analyser) {
  if (!analyser) return FLOOR_DB;
  const samples = new Float32Array(analyser.fftSize);
  analyser.getFloatTimeDomainData(samples);
  const most = samples.reduce((max, one) => Math.max(max, Math.abs(one)), 0);
  return most ? Math.max(FLOOR_DB, 20 * Math.log10(most)) : FLOOR_DB;
}

function drawChannel(x, { level, peak, clipUntil }, now) {
  const { height } = canvas;
  painter.fillStyle = "#1c1d20";
  painter.fillRect(x, 0, BAR_WIDTH, height);
  let bottom = 0;
  for (const range of RANGES) {
    if (level <= range.min) break;
    const part = range.fraction * height;
    const filled =
      ((Math.min(level, range.max) - range.min) / (range.max - range.min)) *
      part;
    painter.fillStyle = range.color;
    painter.fillRect(x, height - bottom - filled, BAR_WIDTH, filled);
    bottom += part;
    // A dark line where the colour changes, so each range reads as its own block.
    if (level >= range.max && range.max >= -36 && range.max < 0) {
      painter.fillStyle = "#000000";
      painter.fillRect(x, Math.round(height - bottom), BAR_WIDTH, 1);
    }
  }
  if (peak.db > level) {
    const held = meterPosition(peak.db);
    painter.fillStyle = held.color;
    painter.fillRect(x, Math.round(height * (1 - held.height)), BAR_WIDTH, 1);
  }
  if (clipUntil > now) {
    painter.fillStyle = "#ff0000";
    painter.fillRect(x, 0, BAR_WIDTH, 3);
  }
}

function step(now) {
  frame = requestAnimationFrame(step);
  const elapsed = Math.min(now - before, 250);
  before = now;
  const analysers = analysersOf(soundOf("source"));
  const fall = (elapsed / 1000) * RELEASE_DB_PER_SECOND;
  channels = channels.map((channel, index) => {
    const read = peakDb(analysers[index]);
    const level = Math.max(read, channel.level - fall);
    return {
      level,
      peak: nextPeak(channel.peak, level, now, elapsed),
      clipUntil: read >= 0 ? now + CLIP_HOLD_MS : channel.clipUntil,
    };
  });
  // For tests and screen readers, which cannot see the drawing.
  const levels = channels.map(({ level }) => Math.round(level));
  canvas.dataset.levels = levels.join(" ");
  painter.clearRect(0, 0, canvas.width, canvas.height);
  drawChannel(0, channels[0], now);
  drawChannel(canvas.width - BAR_WIDTH, channels[1], now);
}

function closePicture() {
  picture?.close();
  picture = null;
  video.srcObject = null;
  video.hidden = true;
}

/** Show the preview while there is a Source, and receive its picture only then. */
export function drawPreview(live, url) {
  const shown = live && url !== "";
  box.hidden = !shown;
  if (!shown || picture?.url !== url) closePicture();
  if (!shown) {
    cancelAnimationFrame(frame);
    frame = 0;
    channels = [silent(), silent()];
    analysersOf(null);
    return;
  }
  picture ??= receive(url, "video", (stream) => {
    video.srcObject = stream;
    video.play().catch(() => {});
  });
  if (!frame) {
    before = performance.now();
    frame = requestAnimationFrame(step);
  }
}
