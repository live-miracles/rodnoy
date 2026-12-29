// Small helpers for building the page.

export const byId = (id) => document.getElementById(id);

/** An element with properties and children; text children are never read as HTML. */
export function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

let lastDrawn = new Map();

/** Redraw a part of the page only if its data has changed, so focus and selection survive. */
export function draw(id, data, build) {
  const drawn = JSON.stringify(data);
  if (lastDrawn.get(id) === drawn) return false;
  lastDrawn.set(id, drawn);
  byId(id).replaceChildren(...build(data));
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
