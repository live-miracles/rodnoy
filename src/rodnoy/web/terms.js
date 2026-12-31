// The Term list screen, and adding a misheard word from the transcript.
import {
  byId,
  call,
  draw,
  element,
  iconButton,
  languageOptions,
  setIcon,
} from "./dom.js";
import { downloadedLanguages } from "./voices.js";

let terms = [];

export async function showTerms() {
  const { done, result } = await call("term_list");
  if (!done) return;
  terms = result;
  drawRows();
}

export function drawTermLanguages(state) {
  const dubbed = state.dubs.map((dub) => dub.language);
  const select = byId("term-language");
  const chosen = select.value;
  const downloaded = downloadedLanguages();
  const drawn = draw("term-language", [dubbed, downloaded], () => {
    const options = languageOptions(state.languages, downloaded);
    // The languages being dubbed come first.
    return [
      ...options.filter((option) => dubbed.includes(option.value)),
      ...options.filter((option) => !dubbed.includes(option.value)),
    ];
  });
  if (!drawn) return;
  if (chosen) select.value = chosen;
  drawRows();
}

function drawRows() {
  byId("term-rows").replaceChildren(...terms.map(termRow));
}

function termRow(term) {
  const language = byId("term-language").value;
  const input = (label, value, change) =>
    element(
      "td",
      {},
      element("input", {
        value,
        placeholder: "–",
        ariaLabel: label,
        onchange: (event) => {
          change(event.target.value);
          void save();
        },
      }),
    );
  const remove = iconButton("remove", "Remove the term", {
    className: "quiet danger",
    onclick: () => {
      terms = terms.filter((other) => other !== term);
      drawRows();
      void save();
    },
  });
  return element(
    "tr",
    {},
    input("Term", term.source, (text) => (term.source = text)),
    input(
      "Variants",
      term.variants.join("; "),
      (text) => (term.variants = text.split(";")),
    ),
    input(
      "Spelling",
      term.spellings[language] ?? "",
      (text) => (term.spellings[language] = text),
    ),
    input("Pronunciation hint", term.pronunciations[language] ?? "", (text) => {
      term.pronunciations[language] = text;
    }),
    element("td", { className: "actions" }, remove),
  );
}

// A row whose term is not filled in yet stays on the screen but is not saved.
const save = () =>
  call(
    "save_terms",
    terms.filter((term) => term.source.trim()),
  );

setIcon(byId("add-term"), "add", "Add a term");
byId("term-language").onchange = drawRows;
byId("add-term").onclick = () => {
  terms.unshift({
    source: "",
    variants: [],
    spellings: {},
    pronunciations: {},
  });
  drawRows();
  byId("term-rows").querySelector("input").focus();
};
byId("import-terms").onclick = async () => {
  if ((await call("import_terms")).done) void showTerms();
};
byId("export-terms").onclick = () => call("export_terms");

/** Offer to add words selected in the Source's text as a variant of a term. */
export function watchSelection() {
  const bar = byId("variant-bar");
  const offer = async () => {
    // Choosing the term in the bar must not close it.
    if (bar.contains(document.activeElement)) return;
    const selection = getSelection();
    const said = selection.anchorNode?.parentElement?.closest(".said");
    const text = selection.toString().trim();
    if (!text || !said?.contains(selection.focusNode)) {
      bar.hidden = true;
      return;
    }
    byId("variant-text").textContent = `“${text}” is`;
    bar.dataset.heard = text;
    if (!bar.hidden) return;
    bar.hidden = false;
    const { done, result } = await call("term_list");
    if (!done) return;
    const names = result
      .map((term) => term.source)
      .sort((one, other) => one.localeCompare(other));
    byId("variant-term").replaceChildren(
      ...names.map((name) => element("option", { value: name }, name)),
    );
  };
  document.addEventListener("selectionchange", () => void offer());
  bar.onsubmit = async (event) => {
    event.preventDefault();
    const term = byId("variant-term").value;
    if (term) await call("add_variant", term, bar.dataset.heard);
    bar.hidden = true;
    getSelection().removeAllRanges();
  };
}
