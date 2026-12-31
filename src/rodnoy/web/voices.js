// The Languages screen: each Target language's Voices, to hear, download and use.
import {
  byId,
  call,
  draw,
  element,
  iconButton,
  languageOptions,
  setIcon,
} from "./dom.js";

let voices = [];
let downloading = "";

export async function loadVoices() {
  const { done, result } = await call("voices");
  if (done) voices = result;
}

export const installedVoices = (language) =>
  voices.filter((voice) => voice.language === language && voice.installed);

/** The languages that have a Voice on this PC, which are listed first. */
export const downloadedLanguages = () => [
  ...new Set(
    voices.filter((voice) => voice.installed).map((voice) => voice.language),
  ),
];

export const hasVoice = (language) =>
  voices.some((voice) => voice.language === language);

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
  const available = [...new Set(voices.map((voice) => voice.language))];
  const downloaded = downloadedLanguages();
  const selected = select.value;
  const drawn = draw("voice-language", [available, downloaded], () =>
    languageOptions(state.languages, downloaded).filter(({ value }) =>
      available.includes(value),
    ),
  );
  if (drawn) select.value = selected || (state.dubs[0]?.language ?? "ru");

  const shown = voices.filter((voice) => voice.language === select.value);
  const chosen = state.dubs.map(({ voice }) => voice);
  draw("voice-rows", [shown, state.downloads, chosen], () =>
    shown.map((voice) => voiceRow(voice, state)),
  );
  drawInstalled(state, chosen);
  showPlaying();
}

/** The downloaded Voices of every language, with what they take up. */
function drawInstalled(state, chosen) {
  const language = (voice) => state.languages[voice.language];
  const installed = voices
    .filter((voice) => voice.installed)
    .sort(
      (one, other) =>
        language(one).localeCompare(language(other)) ||
        one.name.localeCompare(other.name),
    );
  byId("installed").hidden = !installed.length;
  const size = installed.reduce((sum, voice) => sum + voice.size, 0);
  byId("installed-total").textContent =
    `${installed.length} ${installed.length === 1 ? "Voice" : "Voices"}, ${megabytes(size)}`;
  draw("installed-rows", [installed, chosen], () =>
    installed.map((voice) => {
      const row = voiceRow(voice, state);
      row.prepend(element("td", {}, language(voice)));
      return row;
    }),
  );
}

const megabytes = (bytes) => `${Math.round(bytes / 1e6)} MB`;

function voiceRow(voice, state) {
  const licence = voice.licence.startsWith("http")
    ? voice.licence.replace(/^https?:\/\/(www\.)?/, "")
    : voice.licence;
  return element(
    "tr",
    {},
    element("td", {}, voiceTitle(voice)),
    element(
      "td",
      {},
      element("span", { className: "tag" }, voice.quality.replace("_", " ")),
    ),
    element("td", {}, megabytes(voice.size)),
    element(
      "td",
      {},
      element(
        "a",
        {
          className: "address",
          href: voice.card,
          target: "_blank",
          title: "Open the Voice's own page",
        },
        licence,
      ),
      voice.non_commercial
        ? element("div", { className: "warning" }, "Non-commercial use only")
        : null,
    ),
    element(
      "td",
      { className: "actions" },
      playButton(voice),
      " ",
      action(voice, state),
    ),
  );
}

function action(voice, state) {
  const download = state.downloads[voice.key];
  if (download && !download.error)
    return element("progress", {
      max: download.total,
      value: download.received,
    });
  if (voice.installed) {
    if (state.dubs.some((dub) => dub.voice === voice.key))
      return element("span", { className: "hint" }, "In use");
    return iconButton("remove", `Uninstall ${voice.name}`, {
      className: "quiet danger",
      onclick: async () => {
        await call("uninstall_voice", voice.key);
        await loadVoices();
      },
    });
  }
  return element(
    "span",
    {},
    download
      ? element("span", { className: "error" }, `${download.error} `)
      : null,
    iconButton(
      download ? "retry" : "download",
      download
        ? `Try downloading ${voice.name} again`
        : `Download ${voice.name}`,
      { onclick: () => call("download_voice", voice.key) },
    ),
  );
}

const audio = byId("sample");

const isPlaying = (sample) =>
  audio.dataset.sample === sample && !audio.paused && !audio.error;

function playButton(voice) {
  const button = element("button", {
    type: "button",
    className: "sample",
    onclick: () => {
      if (isPlaying(voice.sample)) return audio.pause();
      audio.dataset.sample = audio.src = voice.sample;
      audio.play();
    },
  });
  button.dataset.sample = voice.sample;
  button.dataset.voice = voice.name;
  return button;
}

/** The sample that is playing has a stop button, every other one a play button. */
function showPlaying() {
  for (const button of document.querySelectorAll("button.sample")) {
    const { sample, voice } = button.dataset;
    const icon = isPlaying(sample) ? "stop" : "play";
    // Left alone if unchanged, as this runs on every refresh.
    if (button.dataset.icon === icon) continue;
    button.dataset.icon = icon;
    setIcon(
      button,
      icon,
      icon === "stop" ? "Stop the sample" : `Play a sample of ${voice}`,
    );
  }
}

// A sample that ends or cannot be loaded gives its play button back.
audio.onplay = audio.onpause = audio.onended = audio.onerror = showPlaying;
