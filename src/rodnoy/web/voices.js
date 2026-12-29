// The Languages screen: each Target language's Voices, to hear, download and use.
import { byId, call, draw, element } from "./dom.js";

let voices = [];
let downloading = "";

export async function loadVoices() {
  const { done, result } = await call("voices");
  if (done) voices = result;
}

export const installedVoices = (language) =>
  voices.filter((voice) => voice.language === language && voice.installed);

export const hasVoice = (language) => voices.some((voice) => voice.language === language);

export const voiceTitle = (voice) =>
  `${voice.name}, ${voice.gender}${voice.region ? ` (${voice.region})` : ""}`;

export function showLanguage(language) {
  byId("voice-language").value = language;
}

export async function drawVoices(state) {
  // A download that ended may have installed a Voice.
  const now = Object.keys(state.downloads).join();
  if (now !== downloading) await loadVoices();
  downloading = now;

  const select = byId("voice-language");
  const available = [...new Set(voices.map((voice) => voice.language))].sort((one, other) =>
    state.languages[one].localeCompare(state.languages[other]),
  );
  const drawn = draw("voice-language", available, () =>
    available.map((code) => element("option", { value: code }, state.languages[code])),
  );
  if (drawn) select.value = state.dubs[0]?.language ?? "ru";

  const shown = voices.filter((voice) => voice.language === select.value);
  draw("voice-rows", [shown, state.downloads, state.dubs.map(({ voice }) => voice)], () =>
    shown.map((voice) => voiceRow(voice, state)),
  );
}

function voiceRow(voice, state) {
  const licence = voice.licence.startsWith("http")
    ? voice.licence.replace(/^https?:\/\/(www\.)?/, "")
    : voice.licence;
  return element(
    "tr",
    {},
    element("td", {}, voiceTitle(voice)),
    element("td", {}, voice.quality.replace("_", " ")),
    element("td", {}, `${Math.round(voice.size / 1e6)} MB`),
    element(
      "td",
      {},
      element(
        "a",
        { className: "address", href: voice.card, target: "_blank", title: "Open the Voice's own page" },
        licence,
      ),
      voice.non_commercial
        ? element("div", { className: "warning" }, "Non-commercial use only")
        : null,
    ),
    element(
      "td",
      { className: "actions" },
      element("button", {
        textContent: "▶",
        ariaLabel: `Play a sample of ${voice.name}`,
        onclick: () => play(voice.sample),
      }),
      " ",
      action(voice, state),
    ),
  );
}

function action(voice, state) {
  const download = state.downloads[voice.key];
  if (download && !download.error)
    return element("progress", { max: download.total, value: download.received });
  if (voice.installed) {
    const inUse = state.dubs.some((dub) => dub.voice === voice.key);
    return element("span", { className: "hint" }, inUse ? "In use" : "Downloaded");
  }
  return element(
    "span",
    {},
    download ? element("span", { className: "error" }, `${download.error} `) : null,
    element("button", {
      textContent: download ? "Try again" : "Download",
      onclick: () => call("download_voice", voice.key),
    }),
  );
}

function play(sample) {
  const audio = byId("sample");
  if (audio.src === sample && !audio.paused) return audio.pause();
  audio.src = sample;
  audio.play();
}
