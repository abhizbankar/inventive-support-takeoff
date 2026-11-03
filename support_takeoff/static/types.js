"use strict";

// The type sheets page: every type on the loaded sheets, one sheet at a time or both side by side.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const SHEETS = ["internal", "external"];
const BOTH = "both";

const state = {
  sheet: "internal",
  libs: { internal: null, external: null },
  filter: "all",
  query: "",
  viewing: null,   // the type number open in the viewer
};

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.hidden = false;
  setTimeout(() => { el.hidden = true; }, 7000);
}

function plural(n, one, many = one + "s") { return `${n} ${n === 1 ? one : many}`; }

function listJoin(items) { return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`; }

const className = (s) => ({ internal: "Internal", external: "External", both: "Both" }[s] || "");

const isBoth = () => state.sheet === BOTH;

const shownSheets = () => (isBoth() ? SHEETS : [state.sheet]);

function shortDate(iso) {
  if (!iso) return "";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

async function getJson(path) {
  const res = await fetch(path);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

const typeOf = (sheet, n) => state.libs[sheet]?.types.find((t) => t.type === n);

const pdfUrl = (sheet, page) => `/api/library/${sheet}/sheet.pdf${page ? `#page=${page}` : ""}`;

/* ---------- what the tool does with a type ---------- */

// Measured automatically only when a drawing can be matched to the picture and every letter's edges were read.
const isAuto = (t) => t.recognised && !t.unreadable.length;

function ruleText(t) {
  if (!t.recognised) return "Done by hand: the picture has no channels to match a drawing to";
  if (t.unreadable.length) return `Done by hand: ${listJoin(t.unreadable)} can't be read from the sheet`;
  return "Measured automatically";
}

function lettersHtml(t) {
  const letters = t.dims.length
    ? `<span class="tc-sides">Sides ${t.dims.map((l) => `<b>${esc(l)}${t.starred.includes(l) ? "*" : ""}</b>`).join("")}</span>`
    : `<span class="tc-sides">No sides to measure</span>`;
  const fittings = t.fittings.length ? `<span class="tc-fit">Fittings ${esc(t.fittings.join(", "))}</span>` : "";
  return letters + fittings;
}

// "Type 32" or "Types 6, 32 and 36"
const typesList = (numbers) => `${numbers.length > 1 ? "Types" : "Type"} ${listJoin(numbers.map(String))}`;

const sameShapeShort = (t) => `Looks the same as ${typesList(t.same_shape)}`;

function matchesFilter(t) {
  if (state.filter === "auto") return isAuto(t);
  if (state.filter === "hand") return !isAuto(t);
  return true;
}

function matchesQuery(n) {
  const q = state.query.trim();
  if (!q) return true;
  const digits = q.replace(/\D/g, "");
  return digits !== "" && String(n) === String(Number(digits));
}

/* ---------- page ---------- */

function renderHead() {
  const loaded = shownSheets().filter((s) => state.libs[s]);
  $("t-title").textContent = isBoth() ? "Internal and External types" : `${className(state.sheet)} types`;

  // the PDFs themselves, opened in the browser's viewer
  $("pdf-links").innerHTML = loaded.length
    ? `<span class="mh-label">Open the PDF</span><span class="mh-pdfs">${loaded.map((s) =>
      `<a class="mh-link" href="${pdfUrl(s)}" target="_blank" rel="noopener" title="${esc(state.libs[s].source)}">${isBoth() ? className(s) : esc(state.libs[s].source)}</a>`).join("")}</span>`
    : "";

  if (!loaded.length) {
    $("t-sub").textContent = "";
    return;
  }
  const libs = loaded.map((s) => state.libs[s]);
  const autos = libs.map((l) => l.types.filter(isAuto).length);
  if (!isBoth()) {
    const lib = libs[0];
    const rest = lib.types.length - autos[0];
    $("t-sub").textContent = `${lib.source}, loaded ${shortDate(lib.loaded)}. ${autos[0]} of its ${lib.types.length} types are measured automatically` +
      (rest ? `; tags of the other ${rest} go to manual work.` : ".");
    return;
  }
  const missing = SHEETS.filter((s) => !state.libs[s]);
  $("t-sub").textContent = missing.length
    ? `${libs[0].source}: ${plural(libs[0].types.length, "type")}. No ${missing[0]} type sheet is loaded yet; load it on the check page.`
    : `${libs[0].source} has ${libs[0].types.length} types and ${libs[1].source} has ${libs[1].types.length}. ` +
      `${autos[0]} internal and ${autos[1]} external types are measured automatically; tags of the rest go to manual work.`;
}

function renderFilters() {
  const all = shownSheets().flatMap((s) => state.libs[s]?.types || []);
  const counts = { all: all.length, auto: all.filter(isAuto).length, hand: all.filter((t) => !isAuto(t)).length };
  document.querySelectorAll(".type-filters button").forEach((b) => {
    b.querySelector(".count").textContent = counts[b.dataset.filter];
    b.setAttribute("aria-selected", String(b.dataset.filter === state.filter));
  });
}

function card(t, sheet, { numbered = true, dim = false } = {}) {
  const same = t.same_shape.length ? `<span class="tc-same">${esc(sameShapeShort(t))}</span>` : "";
  return `<button type="button" class="type-card ${isAuto(t) ? "is-auto" : "is-hand"}${dim ? " is-dim" : ""}" data-sheet="${sheet}" data-type="${t.type}">
    ${numbered ? `<span class="tc-no">Type ${t.type}</span>` : ""}
    <span class="tc-paper"><img loading="lazy" src="/api/library/${sheet}/type_${t.type}.png" alt="Type ${t.type} on the ${sheet} type sheet"></span>
    <span class="tc-letters">${lettersHtml(t)}</span>
    <span class="tc-rule">${esc(ruleText(t))}</span>
    ${same}
  </button>`;
}

// The type numbers the page shows, in order: the viewer's Previous and Next follow them.
function visibleNumbers() {
  const numbers = new Set(shownSheets().flatMap((s) => (state.libs[s]?.types || []).map((t) => t.type)));
  return [...numbers].sort((a, b) => a - b).filter((n) => matchesQuery(n) &&
    shownSheets().some((s) => { const t = typeOf(s, n); return t && matchesFilter(t); }));
}

function renderCatalogue() {
  const numbers = visibleNumbers();
  $("t-none").hidden = numbers.length > 0;
  if (!isBoth()) {
    $("catalogue").innerHTML = `<div class="type-cards">${numbers.map((n) => card(typeOf(state.sheet, n), state.sheet)).join("")}</div>`;
    return;
  }
  // Both: the two sheets in mirrored columns, the type number on a centre line between them
  const head = `<div class="pair-head">${SHEETS.map((s) => `<div class="ph-col"><strong>${className(s)}</strong>
    <span>${esc(state.libs[s]?.source || "Not loaded")}</span></div>`).join('<div class="ph-spine"></div>')}</div>`;
  const rows = numbers.map((n) => {
    const cells = SHEETS.map((s) => {
      const t = typeOf(s, n);
      if (t) return card(t, s, { numbered: false, dim: !matchesFilter(t) });
      return state.libs[s] ? `<div class="type-gap">No Type ${n} on the ${s} sheet</div>` : `<div class="type-gap"></div>`;
    });
    return `<div class="pair">${cells[0]}<button type="button" class="spine" data-type="${n}" aria-label="Type ${n} on both sheets">
      <span>Type</span><b>${n}</b></button>${cells[1]}</div>`;
  }).join("");
  $("catalogue").innerHTML = `<div class="type-pairs">${head}${rows}</div>`;
}

function render() {
  document.querySelectorAll(".segmented button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.sheet === state.sheet)));
  renderHead();
  const loaded = shownSheets().some((s) => state.libs[s]);
  $("t-body").hidden = !loaded;
  $("t-empty").hidden = loaded;
  if (!loaded) {
    $("t-empty-text").textContent = isBoth() || !SHEETS.some((s) => state.libs[s])
      ? "No type sheet is loaded yet. Load the client's typical support PDF on the check page."
      : `No ${state.sheet} type sheet is loaded yet. Load its PDF on the check page.`;
    return;
  }
  renderFilters();
  renderCatalogue();
}

function setSheet(sheet) {
  state.sheet = sheet;
  const url = new URL(location.href);
  url.searchParams.set("sheet", sheet);
  history.replaceState(null, "", url);
  render();
}

/* ---------- viewer: one type, large, with its page of the PDF ---------- */

function figure(t, sheet) {
  const lib = state.libs[sheet];
  const notes = [];
  if (t.same_shape.length) {
    notes.push(`${typesList(t.same_shape)} ${t.same_shape.length > 1 ? "have" : "has"} the same channels and plates, so a drawing can't tell them apart. The tool goes by the type in the client list.`);
  }
  if (t.inferred.length) {
    notes.push(`${listJoin(t.inferred)} ${t.inferred.length > 1 ? "use" : "uses"} an edge from another view, because the view ${t.inferred.length > 1 ? "they are" : "it is"} drawn in doesn't show it.`);
  }
  if (t.highlight_missing?.length) {
    notes.push(`Highlight incomplete: ${listJoin(t.highlight_missing)}. Marking the sides lights up only ${t.highlight_missing.length > 1 ? "their labels" : "its label"} on the sheet, because the tool found no dimension line for ${t.highlight_missing.length > 1 ? "them" : "it"}.`);
  }
  return `<figure class="figure view-fig">
    ${isBoth() ? `<figcaption><strong>${className(sheet)}</strong> Type ${t.type}</figcaption>` : ""}
    <div class="paper"><img src="/api/library/${sheet}/type_${t.type}.png" alt="Type ${t.type} on the ${sheet} type sheet"></div>
    <div class="vf-info">
      <p class="tc-letters">${lettersHtml(t)}</p>
      <p class="vf-rule ${isAuto(t) ? "on" : "off"}">${esc(ruleText(t))}</p>
      ${notes.map((n) => `<p class="vf-note">${esc(n)}</p>`).join("")}
      <a class="btn" href="${pdfUrl(sheet, t.page)}" target="_blank" rel="noopener">Open page ${t.page} of ${esc(lib.source)}</a>
    </div>
  </figure>`;
}

function openViewer(n) {
  state.viewing = n;
  const dialog = $("viewer");
  const sheets = shownSheets().filter((s) => state.libs[s]);
  const on = sheets.filter((s) => typeOf(s, n));
  $("v-title").textContent = isBoth() ? `Type ${n}` : `${className(state.sheet)} Type ${n}`;
  $("v-sub").textContent = isBoth()
    ? (on.length === sheets.length ? `On both type sheets` : `Only on the ${on[0]} type sheet`)
    : `${state.libs[state.sheet].source}, page ${typeOf(state.sheet, n).page}`;
  $("v-figures").classList.toggle("is-pair", isBoth());
  $("v-figures").innerHTML = sheets.map((s) => {
    const t = typeOf(s, n);
    return t ? figure(t, s) : `<figure class="figure view-fig"><figcaption><strong>${className(s)}</strong></figcaption>
      <div class="paper type-gap">No Type ${n} on the ${s} sheet</div></figure>`;
  }).join("");
  const numbers = visibleNumbers();
  const i = numbers.indexOf(n);
  $("v-prev").disabled = i <= 0;
  $("v-next").disabled = i < 0 || i >= numbers.length - 1;
  if (!dialog.open) {
    dialog.showModal();
    $("v-title").focus();
  }
  dialog.scrollTop = 0;
}

function stepViewer(delta) {
  const numbers = visibleNumbers();
  const i = numbers.indexOf(state.viewing);
  if (i < 0 || !numbers[i + delta]) return;
  openViewer(numbers[i + delta]);
}

/* ---------- start ---------- */

function wire() {
  document.querySelectorAll(".segmented button").forEach((b) => b.addEventListener("click", () => setSheet(b.dataset.sheet)));
  document.querySelectorAll(".type-filters button").forEach((b) => b.addEventListener("click", () => {
    state.filter = b.dataset.filter;
    render();
  }));
  $("t-search").addEventListener("input", (e) => { state.query = e.target.value; renderCatalogue(); });
  $("catalogue").addEventListener("click", (e) => {
    const target = e.target.closest(".type-card, .spine");
    if (target) openViewer(Number(target.dataset.type));
  });
  $("v-close").addEventListener("click", () => $("viewer").close());
  $("v-prev").addEventListener("click", () => stepViewer(-1));
  $("v-next").addEventListener("click", () => stepViewer(1));
  $("viewer").addEventListener("click", (e) => { if (e.target === $("viewer")) $("viewer").close(); });
  $("viewer").addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); stepViewer(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); stepViewer(1); }
  });
  $("viewer").addEventListener("close", () => {
    document.querySelector(`.type-card[data-type="${state.viewing}"], .spine[data-type="${state.viewing}"]`)?.focus();
  });
}

async function start() {
  wire();
  try {
    const [status, ...libs] = await Promise.all([getJson("/api/status"), ...SHEETS.map((s) => getJson(`/api/library/${s}`))]);
    SHEETS.forEach((s, i) => { state.libs[s] = libs[i]; });
    if (status?.app_name) {
      document.querySelector(".masthead h1").textContent = status.app_name;
      document.title = `Type sheets: ${status.app_name}`;
    }
  } catch (err) {
    $("t-sub").textContent = "";
    toast(`The type sheets couldn't be read. ${err.message}`);
    return;
  }
  // The check page says which sheet to open; otherwise show what is loaded.
  const asked = new URLSearchParams(location.search).get("sheet");
  const loaded = SHEETS.filter((s) => state.libs[s]);
  setSheet([...SHEETS, BOTH].includes(asked) ? asked : loaded.length === 2 ? BOTH : loaded[0] || "internal");
}

start();
