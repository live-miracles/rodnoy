import {
  byId,
  call,
  draw,
  element,
  icon,
  iconButton,
  languageOptions,
  setIcon,
  showMessage,
} from "./dom.js";
import {
  downloadedLanguages,
  drawVoices,
  hasVoice,
  installedVoices,
  loadVoices,
  showLanguage,
  voiceTitle,
} from "./voices.js";
import { drawSetup } from "./setup.js";
import { drawTermLanguages, showTerms, watchSelection } from "./terms.js";
import { doll } from "./doll.js";
import { drawListening, hearsSource, listensToSource } from "./listen.js";
import { drawPreview } from "./preview.js";

const REFRESH_MS = 300;
let settingsFilled = false;
let liveDubs = [];
let newestPhrase = 0;

const logo = doll(34, "listens", "blinks");
logo.onanimationend = () => logo.classList.remove("hop");
byId("logo").replaceWith(logo);

const isLive = (dub) => dub.status === "running" && dub.live;

/** The dolls' sound waves move while a Dub is live, and the logo hops as one goes live. */
function drawLive(dubs) {
  const live = dubs.filter(isLive).map((dub) => dub.language);
  document.body.classList.toggle("live", live.length > 0);
  if (live.some((language) => !liveDubs.includes(language)))
    logo.classList.add("hop");
  liveDubs = live;
}

/** A file played as the Source, to try rodnoy without a live feed. */
function testFile({ name, playing, error }) {
  const choose = iconButton(
    "folder",
    name ? "Choose another Test file" : "Choose a Test file",
    {
      className: "quiet",
      disabled: playing,
      onclick: () => call("choose_file"),
    },
  );
  const button = iconButton(
    playing ? "stop" : "play",
    `${playing ? "Stop" : "Play"} ${name}`,
    {
      className: playing ? "" : "soft",
      onclick: async () => {
        // Starting takes a second, in which a second click would start it anew.
        button.disabled = true;
        await call(playing ? "stop_file" : "play_file");
        button.disabled = false;
      },
    },
  );
  return [
    element(
      "div",
      { className: "row" },
      element(
        "span",
        { className: "hint", title: name },
        name ? `Test file: ${name}` : "No Test file chosen",
      ),
      choose,
      name ? button : null,
    ),
    error ? element("p", { className: "error" }, error) : "",
  ];
}

/** A missing Source is only a fault while a Dub runs or the Operator listens. */
function sourceState([live, looked, address]) {
  if (live) return [statusLight("Live", "live")];
  return [
    looked ? statusLight("No Source", "bad") : "",
    element("span", { className: "hint" }, "Send to"),
    ...addressParts(address),
  ];
}

/** An SRT address with its copy button. */
const addressParts = (address) => [
  element(
    "span",
    { className: "name address", title: address },
    element("bdi", {}, address),
  ),
  copyButton("SRT address", address),
];

const statusLight = (text, light) =>
  element(
    "p",
    { className: `status ${light}` },
    element("span", { className: "light" }),
    text,
  );

function drawSource(live, looked) {
  const light = document.querySelector("#source .light");
  light.className = `light ${live ? "live" : looked ? "bad" : ""}`;
  const text = live ? "Source is live" : "No Source";
  byId("source-text").textContent = byId("source").title = text;
}

const STATUS = {
  stopped: ["Stopped", ""],
  starting: ["Starting, loading the models…", "wait"],
  running: ["Live", "live"],
  stopping: ["Stopping…", "wait"],
};

function startButton([language, name, status]) {
  const stopped = status === "stopped";
  return [
    iconButton(
      stopped ? "play" : "stop",
      `${stopped ? "Start" : "Stop"} ${name}`,
      {
        className: stopped ? "soft" : "",
        disabled: status === "starting" || status === "stopping",
        onclick: () => call(stopped ? "start" : "stop", language),
      },
    ),
  ];
}

function dubCard(dub) {
  let [text, light] = STATUS[dub.status];
  if (dub.status === "running" && !dub.live)
    [text, light] = ["Connecting to SRT…", "wait"];
  const stopped = dub.status === "stopped";
  return [
    stopped
      ? null
      : element(
          "div",
          { className: "row" },
          statusLight(text, light),
          element("span", { className: "name hint" }, chosenVoiceTitle(dub)),
          dub.delay !== null
            ? element(
                "p",
                { className: "delay" },
                element("strong", {}, `${dub.delay.toFixed(1)} s`),
                "behind",
              )
            : null,
        ),
    dub.status === "starting"
      ? element("div", { className: "loading" }, doll(51), doll(34), doll(17))
      : null,
    dub.error ? element("p", { className: "error" }, dub.error) : null,
    stopped
      ? element(
          "div",
          { className: "row" },
          voiceChoice(dub),
          iconButton("remove", `Remove ${dub.name}`, {
            className: "quiet danger",
            onclick: () => call("remove_dub", dub.language),
          }),
        )
      : null,
    element("div", { className: "row" }, ...addressParts(dub.address)),
  ].filter((part) => part !== null);
}

function chosenVoiceTitle(dub) {
  const voice = installedVoices(dub.language).find(
    ({ key }) => key === dub.voice,
  );
  return voice ? voiceTitle(voice) : dub.voice;
}

function voiceChoice(dub) {
  const voices = installedVoices(dub.language);
  const more = element("option", { value: "more" }, "Download another Voice…");
  const none = dub.voice
    ? null
    : element("option", { value: "" }, "No Voice chosen");
  const select = element(
    "select",
    {
      ariaLabel: "Voice",
      onchange: async (event) => {
        const choice = event.target.value;
        event.target.value = dub.voice;
        if (choice !== "more")
          return call("choose_voice", dub.language, choice);
        showLanguage(dub.language);
        document.querySelector('[data-screen="languages"]').click();
      },
    },
    none,
    ...voices.map((voice) =>
      element("option", { value: voice.key }, voiceTitle(voice)),
    ),
    more,
  );
  select.value = dub.voice;
  // The chosen Voice may not be downloaded on this PC.
  if (select.selectedIndex < 0) {
    select.prepend(
      element("option", { value: dub.voice }, `${dub.voice}, not downloaded`),
    );
    select.value = dub.voice;
  }
  return select;
}

function phraseRow(phrase, languages) {
  const translations = Object.entries(phrase.dubs).map(([language, dub]) => {
    const skipped = dub.status !== "spoken" && dub.status !== "waiting";
    const note =
      dub.status === "spoken"
        ? `${dub.delay.toFixed(1)} s behind`
        : dub.status === "waiting"
          ? "waiting to be spoken"
          : `left out: ${dub.status}`;
    return element(
      "p",
      { className: "translation" },
      element(
        "span",
        { className: "tag", title: languages[language] },
        language.toUpperCase(),
      ),
      element(
        "span",
        {},
        element("span", { lang: language }, dub.text),
        " ",
        element(
          "span",
          { className: `note ${skipped ? "warning" : ""}` },
          note,
        ),
      ),
    );
  });
  const said = element("p", { className: "said" }, phrase.text);
  const className = phrase.number > newestPhrase ? "phrase new" : "phrase";
  return element(
    "div",
    { className },
    said,
    element("div", {}, ...translations),
  );
}

function emptyTranscript() {
  return element(
    "div",
    { className: "empty" },
    doll(68, "listens", "blinks"),
    element("p", {}, "What the speaker says and its translations appear here."),
  );
}

function drawTranscript(state) {
  const box = byId("transcript");
  // Selected text would be lost, so the transcript stands still meanwhile.
  const selection = getSelection();
  if (!selection.isCollapsed && box.contains(selection.anchorNode)) return;
  const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  const drawn = draw("transcript", state.phrases, (phrases) =>
    phrases.length
      ? phrases.map((phrase) => phraseRow(phrase, state.languages))
      : [emptyTranscript()],
  );
  if (drawn)
    newestPhrase = Math.max(
      newestPhrase,
      ...state.phrases.map((phrase) => phrase.number),
    );
  if (drawn && atEnd) box.scrollTop = box.scrollHeight;
}

function drawTheme(theme) {
  if (document.documentElement.dataset.theme === theme) return;
  document.documentElement.dataset.theme = theme;
  byId("theme").value = theme;
}

function copyButton(label, value) {
  const copy = iconButton("copy", `Copy ${label}`, {
    className: "quiet",
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(value);
      } catch {
        return showMessage(
          `Could not copy. Select the ${label} and press Ctrl+C.`,
        );
      }
      setIcon(copy, "check", "Copied");
      setTimeout(() => setIcon(copy, "copy", `Copy ${label}`), 1500);
    },
  });
  return copy;
}

function detailRow([label, value]) {
  return element(
    "div",
    { className: "detail" },
    element("span", {}, label),
    element("span", { className: "address" }, value),
    copyButton(label, value),
  );
}

/** What to fill in where the Source is sent from. */
function drawSourceDetails({ host, port, stream_id, address }) {
  const details = [
    ["Host", host],
    ["Port", String(port)],
    ["Stream ID", stream_id],
    ["Full URL", address],
  ];
  draw("source-details", details, (rows) => rows.map(detailRow));
}

function drawSettings(state, anyRunning) {
  const form = byId("settings-form");
  if (!settingsFilled) {
    form.source_language.replaceChildren(...languageOptions(state.languages));
    for (const [name, value] of Object.entries(state.settings)) {
      const field = form.elements[name];
      if (!field) continue;
      if (field.type === "checkbox") field.checked = value;
      else field.value = value;
    }
    settingsFilled = true;
  }
  for (const field of form.elements) field.disabled = anyRunning;
  byId("settings-hint").hidden = !anyRunning;
}

byId("settings-form").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.target;
  const { done } = await call("save_settings", {
    source_language: form.source_language.value,
    translate_others: form.translate_others.checked,
    ollama_url: form.ollama_url.value,
    ollama_model: form.ollama_model.value,
    subject: form.subject.value,
    polite: form.polite.checked,
    srt_port: Number(form.srt_port.value),
  });
  if (done) settingsFilled = false;
};

byId("theme").onchange = (event) => call("choose_theme", event.target.value);

byId("add-dub").onchange = async (event) => {
  await call("add_dub", event.target.value);
  event.target.value = "";
};

for (const button of document.querySelectorAll("nav button")) {
  // The tooltip is the button's name while a narrow window hides the label.
  button.title = button.textContent;
  button.replaceChildren(
    icon(button.dataset.icon),
    element("span", { className: "label" }, button.title),
  );
  button.onclick = () => {
    for (const other of document.querySelectorAll("nav button"))
      other.ariaCurrent = other === button ? "page" : null;
    for (const screen of document.querySelectorAll(".screen"))
      screen.hidden = screen.id !== button.dataset.screen;
    if (button.dataset.screen === "terms") void showTerms();
  };
}

function drawUpdate(update) {
  byId("update").hidden = update.status === "none";
  draw("update", update, () => {
    const downloaded = update.status === "downloaded";
    return [
      element("span", {}, `Update available: rodnoy ${update.version}`),
      update.allowed && !downloaded
        ? iconButton("download", `Download rodnoy ${update.version}`, {
            className: "main",
            onclick: () => call("download_update"),
          })
        : "",
      update.status === "downloading"
        ? element("progress", { max: update.total, value: update.received })
        : "",
      update.allowed && downloaded
        ? element("button", {
            textContent: "Install and restart",
            className: "main",
            onclick: () => call("install_update"),
          })
        : "",
      !update.allowed && update.status !== "downloading"
        ? element(
            "span",
            { className: "hint" },
            `Stop every Dub to ${downloaded ? "install" : "download"} it.`,
          )
        : "",
      update.error ? element("span", { className: "error" }, update.error) : "",
    ];
  });
}

async function refresh() {
  try {
    const state = await window.pywebview.api.state();
    const anyRunning = state.dubs.some((dub) => dub.status !== "stopped");
    drawTheme(state.settings.theme);
    draw("problems", state.problems, (problems) =>
      problems.map((problem) => element("p", {}, problem)),
    );
    const live = state.source.live || hearsSource();
    const looked = anyRunning || listensToSource();
    drawSource(live, looked);
    drawPreview(live, state.source.preview);
    drawSourceDetails(state.source);
    draw("source-state", [live, looked, state.source.address], sourceState);
    draw("test-file", state.file, testFile);
    drawLive(state.dubs);
    await drawVoices(state);
    const taken = state.dubs.map((dub) => dub.language);
    draw("dub-list", taken, () => {
      if (!taken.length)
        return [element("p", { className: "no-dubs" }, "Add a Dub to start.")];
      return taken.map((language) =>
        element(
          "article",
          { className: "dub card" },
          element(
            "div",
            { className: "row" },
            element("h3", { className: "name" }, state.languages[language]),
            // Apart, or each phrase would redraw the volume while it is being moved.
            element("div", {
              id: `listen-${language}`,
              className: "row listen",
            }),
            element("div", { id: `start-${language}`, className: "parts" }),
          ),
          element("div", { id: `dub-${language}`, className: "parts" }),
        ),
      );
    });
    // Each on its own, so a Dub that speaks does not close another's open list of Voices.
    for (const dub of state.dubs) {
      const installed = installedVoices(dub.language).length;
      draw(
        `start-${dub.language}`,
        [dub.language, dub.name, dub.status],
        startButton,
      );
      draw(`dub-${dub.language}`, [dub, installed], () => dubCard(dub));
    }
    await drawListening(state);
    const downloaded = downloadedLanguages();
    draw("add-dub", [taken, downloaded], () => [
      element("option", { value: "" }, "Add a Dub…"),
      ...languageOptions(state.languages, downloaded).filter(
        ({ value }) => hasVoice(value) && !taken.includes(value),
      ),
    ]);
    drawTranscript(state);
    drawTermLanguages(state);
    drawSetup(state);
    drawUpdate(state.update);
    drawSettings(state, anyRunning);
  } finally {
    setTimeout(refresh, REFRESH_MS);
  }
}

async function open() {
  await loadVoices();
  void refresh();
}

watchSelection();
// pywebview makes `api` first and puts the functions in it later, just before its event.
if (window.pywebview?.api?.state) void open();
else addEventListener("pywebviewready", () => void open(), { once: true });
