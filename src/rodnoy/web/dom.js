// Small helpers for building the page.

export const byId = (id) => document.getElementById(id);

/** An element with properties and children; text children are never read as HTML. */
export function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(
    ...children.filter((child) => child !== null && child !== undefined),
  );
  return node;
}

// Drawn on a 24×24 grid. The solid ones are filled, the others are lines.
const ICONS = {
  play: "M8 5v14l11-7z",
  stop: "M7 7h10v10H7z",
  download: "M12 4v11M7 11l5 5 5-5M5 20h14",
  retry: "M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5",
  folder: "M3 6h6l2 3h10v11H3z",
  remove: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  add: "M12 5v14M5 12h14",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  headphones:
    "M4 15v-2a8 8 0 0 1 16 0v2M4 14h3v6H5a1 1 0 0 1-1-1zM20 14h-3v6h2a1 1 0 0 0 1-1z",
  check: "M5 12l5 5 9-10",
  dubs: "M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4",
  languages:
    "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18",
  terms: "M5 4h14v16H5zM9 4v16M12 9h4M12 13h4",
  settings:
    "M4 7h9M19 7h1M4 17h1M11 17h9M16 4a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM8 14a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  setup: "M3 5h18v11H3zM8 20h8M12 16v4",
};
const SOLID = ["play", "stop"];

export function icon(name) {
  const svg = (tag) =>
    document.createElementNS("http://www.w3.org/2000/svg", tag);
  const drawing = svg("svg");
  drawing.setAttribute("viewBox", "0 0 24 24");
  drawing.setAttribute("aria-hidden", "true");
  if (SOLID.includes(name)) drawing.classList.add("solid");
  const path = svg("path");
  path.setAttribute("d", ICONS[name]);
  drawing.append(path);
  return drawing;
}

/** Show an icon on a button; `label` is its tooltip and its name to screen readers. */
export function setIcon(button, name, label) {
  button.classList.add("icon");
  button.title = button.ariaLabel = label;
  button.replaceChildren(icon(name));
}

export function iconButton(name, label, properties = {}) {
  const button = element("button", { type: "button", ...properties });
  setIcon(button, name, label);
  return button;
}

const lastDrawn = new WeakMap();

/** Redraw a part of the page only if its data has changed, so focus and selection survive. */
export function draw(id, data, build) {
  const node = byId(id);
  const drawn = JSON.stringify(data);
  if (lastDrawn.get(node) === drawn) return false;
  lastDrawn.set(node, drawn);
  node.replaceChildren(...build(data));
  return true;
}

export function showMessage(text) {
  byId("message").textContent = text;
  byId("message").hidden = !text;
}

/** Call rodnoy's Python side; a refusal is shown to the Operator. */
export async function call(name, ...values) {
  try {
    const result = await window.pywebview.api[name](...values);
    showMessage("");
    return { done: true, result };
  } catch (error) {
    showMessage(error.message ?? String(error));
    return { done: false };
  }
}

/** The languages by name, those in `first` ahead of the others. */
export const languageOptions = (languages, first = []) =>
  Object.entries(languages)
    .sort(([, one], [, other]) => one.localeCompare(other))
    .sort(([one], [other]) => first.includes(other) - first.includes(one))
    .map(([code, name]) => element("option", { value: code }, name));
