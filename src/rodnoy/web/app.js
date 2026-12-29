import { byId, call, draw, element, showMessage } from "./dom.js";

const REFRESH_MS = 300;
let settingsFilled = false;
let shownError = "";

function drawSource(source, anyRunning) {
  const light = document.querySelector("#source .light");
  light.className = `light ${source.live ? "live" : anyRunning ? "bad" : ""}`;
  byId("source-text").textContent = source.live
    ? "Source is live"
    : `${anyRunning ? "No Source. " : ""}Send it to ${source.address}`;
}

const STATUS = {
  stopped: ["Stopped", ""],
  starting: ["Starting, loading the models…", "wait"],
  running: ["Live", "live"],
  stopping: ["Stopping…", "wait"],
};

function dubCard(dub) {
  let [text, light] = STATUS[dub.status];
  if (dub.status === "running" && !dub.live) [text, light] = ["Not reaching SRT", "bad"];
  const stopped = dub.status === "stopped";
  const button = element("button", {
    textContent: stopped ? "Start" : "Stop",
    className: stopped ? "main" : "",
    disabled: dub.status === "starting" || dub.status === "stopping",
    onclick: () => call(stopped ? "start" : "stop", dub.language),
  });
  return element(
    "article",
    { className: "dub" },
    element("div", { className: "row" }, element("h2", {}, dub.name), button),
    element("p", {}, element("span", { className: `light ${light}` }), ` ${text}`),
    dub.error ? element("p", { className: "error" }, dub.error) : null,
    dub.delay !== null && !stopped
      ? element("p", { className: "delay" }, `${dub.delay.toFixed(1)} s behind`)
      : null,
    element("p", { className: "hint" }, dub.voice || "No Voice chosen"),
    element("p", { className: "address" }, dub.address),
    stopped
      ? element("button", { textContent: "Remove", onclick: () => call("remove_dub", dub.language) })
      : null,
  );
}

function phraseRow(phrase, languages) {
  const translations = Object.entries(phrase.dubs).map(([language, dub]) => {
    const note =
      dub.status === "spoken"
        ? `${dub.delay.toFixed(1)} s behind`
        : dub.status === "waiting"
          ? "waiting to be spoken"
          : `left out: ${dub.status}`;
    return element(
      "p",
      { className: "translation", lang: language },
      dub.text,
      element("span", { className: "note" }, ` ${languages[language]}, ${note}`),
    );
  });
  const row = element("div", { className: "phrase" }, element("p", {}, phrase.text), ...translations);
  row.dataset.source = phrase.text;
  return row;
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
      : [element("p", { className: "hint" }, "What the speaker says and its translations appear here.")],
  );
  if (drawn && atEnd) box.scrollTop = box.scrollHeight;
}

const languageOptions = (languages) =>
  Object.entries(languages)
    .sort(([, one], [, other]) => one.localeCompare(other))
    .map(([code, name]) => element("option", { value: code }, name));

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
    srt_port: Number(form.srt_port.value),
  });
  if (done) settingsFilled = false;
};

byId("add-dub").onchange = async (event) => {
  await call("add_dub", event.target.value);
  event.target.value = "";
};

for (const button of document.querySelectorAll("nav button")) {
  button.onclick = () => {
    for (const other of document.querySelectorAll("nav button"))
      other.classList.toggle("current", other === button);
    for (const screen of document.querySelectorAll(".screen"))
      screen.hidden = screen.id !== button.dataset.screen;
  };
}

async function refresh() {
  try {
    const state = await window.pywebview.api.state();
    const anyRunning = state.dubs.some((dub) => dub.status !== "stopped");
    if (state.error !== shownError) showMessage((shownError = state.error));
    drawSource(state.source, anyRunning);
    draw("dub-list", state.dubs, (dubs) => dubs.map(dubCard));
    const taken = state.dubs.map((dub) => dub.language);
    draw("add-dub", taken, () => [
      element("option", { value: "" }, "Add a Dub…"),
      ...languageOptions(state.languages).filter((option) => !taken.includes(option.value)),
    ]);
    drawTranscript(state);
    drawSettings(state, anyRunning);
  } finally {
    setTimeout(refresh, REFRESH_MS);
  }
}

if (window.pywebview?.api) refresh();
else addEventListener("pywebviewready", refresh, { once: true });
