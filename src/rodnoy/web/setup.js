// The Setup screen: what this PC still needs. Its tab goes away once there is nothing left.
import { byId, call, draw, element, icon } from "./dom.js";

const OLLAMA_CHECK_MS = 3000;
let opened = false;
let lastCheck = 0;

const gigabytes = (bytes) =>
  bytes >= 1e9
    ? `${(bytes / 1e9).toFixed(1)} GB`
    : `${Math.round(bytes / 1e6)} MB`;

export function drawSetup(state) {
  const { setup, downloads } = state;
  const complete = setup.ready && setup.ollama.status === "ready";
  const screen = byId("setup");
  byId("setup-tab").hidden = complete && screen.hidden;
  // Shown by itself only once, or it would pull the Operator back from another screen.
  if (!opened && !setup.ready) byId("setup-tab").click();
  opened = true;
  if (
    setup.ollama.status !== "ready" &&
    Date.now() - lastCheck > OLLAMA_CHECK_MS
  ) {
    lastCheck = Date.now();
    // Not through call(), which would clear a message the Operator should read.
    window.pywebview.api.check_ollama();
  }
  draw("setup-parts", [setup.parts, downloads], () => parts(setup, downloads));
  draw("setup-ollama", setup.ollama, ollama);
}

function parts(setup, downloads) {
  const missing = setup.parts.filter((part) => part.status === "missing");
  const size = missing.reduce((sum, part) => sum + part.size, 0);
  const voices = Object.entries(downloads).map(([key, download]) => ({
    name: `Voice ${key}`,
    size: download.total,
    received: download.received,
    error: download.error,
    status: download.error ? "missing" : "installing",
  }));
  return [
    element(
      "h3",
      {},
      setup.ready ? "This PC has everything rodnoy needs" : "Set up this PC",
    ),
    ...[...setup.parts, ...voices].map(partRow),
    missing.length
      ? element("button", {
          className: "main",
          textContent: `${missing.some((part) => part.error) ? "Try again" : "Download"} (${gigabytes(size)})`,
          onclick: () => call("install"),
        })
      : "",
  ];
}

function partRow({ name, size, status, received, error }) {
  const progress =
    status === "installing"
      ? element("progress", { max: size, value: received })
      : status === "ready"
        ? element("span", { className: "ready" }, icon("check"), "Ready")
        : element("span", { className: "hint" }, gigabytes(size));
  return element(
    "div",
    { className: "part" },
    name,
    progress,
    error ? element("span", { className: "error" }, error) : "",
  );
}

function ollama({ status, model, received, total, error }) {
  const text = {
    checking: "Looking for Ollama…",
    unreachable:
      "Ollama does not answer. Install it from ollama.com and start it, or set its address under Settings.",
    "no model": `Ollama is running, but does not have the translation model ${model}.`,
    pulling: `Ollama is downloading ${model}.`,
    ready: `Ollama is running and has ${model}.`,
  }[status];
  return [
    element("h3", {}, "Translation (Ollama)"),
    element("p", {}, text),
    error ? element("p", { className: "error" }, error) : "",
    status === "pulling"
      ? element("progress", total ? { max: total, value: received } : {})
      : "",
    status === "no model"
      ? element("button", {
          className: "main",
          textContent: `Download ${model}`,
          onclick: () => call("pull_model"),
        })
      : "",
  ];
}
