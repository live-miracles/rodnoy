// The doll of icon.svg, drawn into the page so that its eyes and sound wave can move.

const file = await (await fetch("icon.svg")).text();
const drawing = new DOMParser().parseFromString(
  file,
  "image/svg+xml",
).documentElement;

/** A doll `size` pixels square. A multiple of 17 keeps its edges sharp. */
export function doll(size, ...classes) {
  const svg = document.importNode(drawing, true);
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("doll", ...classes);
  return svg;
}
