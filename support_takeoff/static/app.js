"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Server result codes, shown in plain words. `group` drives the filters.
const STATUS = {
  "OK": { label: "Measured", tone: "ok", group: "measured" },
  "TYPE MISMATCH": { label: "Type mismatch", tone: "bad", group: "mismatch" },
  "NOT AN EXACT MATCH": { label: "Manual work", tone: "warn", group: "manual" },
  "NOT RECOGNISED": { label: "Manual work", tone: "warn", group: "manual" },
  "TYPE NOT ON SHEET": { label: "Manual work", tone: "warn", group: "manual" },
  "READ FAILED": { label: "Couldn't open", tone: "warn", group: "manual" },
  "NO DWG": { label: "No drawing", tone: "warn", group: "nodwg" },
  "DWG NOT IN LIST": { label: "Not in client list", tone: "warn", group: "manual" },
  "UNIQUE – SKIPPED": { label: "Unique", tone: "muted", group: "skipped" },
  "WRONG SHEET": { label: "Wrong sheet", tone: "bad", group: "manual" },
  "OTHER SHEET": { label: "Other sheet", tone: "muted", group: "skipped" },
};

const SHEETS = ["internal", "external"];
const BOTH = "both";   // both sheets: each tag against the sheet its row names, or the one its drawing fits

const state = {
  cls: BOTH,
  status: null,
  library: { internal: null, external: null },
  client: null,
  clientCheck: null,     // what the server found in the chosen client list (its Internal/External column)
  dwgs: [],
  existing: null,
  nameEdited: false,
  job: null,
  spanShowsJob: false,   // the dimension line shows the job's progress, not the hint for the next run
  rows: new Map(),
  order: [],
  filter: "all",
  query: "",
  page: 0,
  pageSize: 50,          // rows per page in the results table; 0 = all
  selected: null,
  lastRow: null,
  pollTimer: null,
  onlySheet: "",         // both sheets loaded but every tag was checked against this one: one report
};

/* ---------- helpers ---------- */

async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.headers.get("content-type")?.includes("json") ? res.json() : res.text();
}

let toastTimer;
function toast(message, tone = "error") {
  const el = $("toast");
  el.textContent = message;
  el.classList.toggle("is-info", tone === "info");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 7000);
}

function plural(n, one, many = one + "s") { return `${n} ${n === 1 ? one : many}`; }

function listJoin(items) { return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`; }

// The project code a list is named after ("PRJ1 L2 SUPPORT Tags.xlsx" -> "PRJ1"); none for names like "Internal - Master list".
function projectFrom(filename) {
  const first = filename.replace(/\.[^.]+$/, "").split(/[\s_-]+/)[0] || "";
  return /\d/.test(first) ? first : "";
}

function defaultReportName(cls = state.cls) {
  const project = state.client ? projectFrom(state.client.name) : "";
  return `${project ? project + " " : ""}${(cls === BOTH ? "internal" : cls).toUpperCase()} SUPPORT_UPDATED`;
}

function reportName(sheet = "") {
  const input = sheet ? $(`report-name-${sheet}`) : $("report-name");
  return input.value.trim() || defaultReportName(sheet || state.cls);
}

const jobClass = () => state.job?.support_class || state.cls;

const isBoth = () => state.cls === BOTH;

// The type sheet a result was checked against (a run against both sheets says per tag).
const sheetOf = (r) => r.sheet || (jobClass() === BOTH ? "" : jobClass());

const isRunning = () => !!state.job && ["queued", "running"].includes(state.job.state);

const className = (cls) => ({ internal: "Internal", external: "External", both: "Both" }[cls] || "");

// "2026-10-29" -> "29 Oct 2026"
function shortDate(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00`);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/* ---------- header and the three files ---------- */

function renderConsole() {
  const el = $("console");
  const s = state.status;
  if (!s) return;
  if (s.app_name) {
    document.title = s.app_name;
    document.querySelector(".masthead h1").textContent = s.app_name;
  }
  if (s.console) {
    el.textContent = s.console_name;
    el.title = s.console;
    el.classList.remove("is-missing");
  } else {
    el.textContent = s.console_hint || "Not found: install AutoCAD or the free DWG TrueView";
    el.classList.add("is-missing");
  }
}

function syncReportName() {
  if (!state.nameEdited) $("report-name").value = defaultReportName();
  $("report-name").placeholder = defaultReportName();
  document.querySelectorAll(".report-input").forEach((input) => {
    if (!input.dataset.edited) input.value = defaultReportName(input.dataset.sheet);
    input.placeholder = defaultReportName(input.dataset.sheet);
  });
}

// A changed file means the next run differs from the one shown, so the dimension line goes back to the hint.
function inputsChanged() {
  if (!isRunning()) state.spanShowsJob = false;
  updateRunButton();
}

function setClass(cls) {
  state.cls = cls;
  document.querySelectorAll(".segmented button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.class === cls)));
  if (cls === BOTH && state.existing) setExisting(null);   // adding to a report works one sheet at a time
  $("existing-link").closest(".pick").hidden = cls === BOTH;
  syncReportName();
  renderPdfSlot();
  renderClientNote();
  inputsChanged();
}

function renderPdfSlot() {
  const both = isBoth();
  $("pdf-pick").hidden = both;
  $("pdf-pair").hidden = !both;
  $("pdf-what").hidden = !both;
  $("switch-class").hidden = both;
  if (both) {
    const libs = SHEETS.map((c) => [c, state.library[c]]);
    $("step-pdf").classList.toggle("is-done", libs.every(([, l]) => l));
    // one half per sheet, each above its own button
    $("pdf-file").closest(".step-file").classList.add("is-pair");
    $("pdf-file").innerHTML = libs.map(([c, l]) => `<span class="pdf-half${l ? " is-loaded" : ""}">
      <small>${className(c)}${l ? `, ${plural(l.types.length, "type")}` : ""}</small>
      <span title="${esc(l?.source || "")}">${l ? esc(l.source) : "No PDF yet"}</span></span>`).join("");
    $("pdf-short-label").textContent = "Internal and External type sheets";
    $("pdf-short").textContent = libs.map(([c, l]) => (l ? l.source : `no ${c} sheet`)).join(", ");
    $("pdf-short").title = $("pdf-short").textContent;
    SHEETS.forEach((c) => { $(`pdf-btn-${c}`).textContent = state.library[c] ? `Change ${c}` : `${className(c)} PDF`; });
    $("show-types").hidden = !libs.some(([, l]) => l);
    $("show-types").textContent = "View the types on both sheets";
    $("show-types").href = "/types?sheet=both";
    $("remove-pdf").hidden = true;
    return;
  }
  const lib = state.library[state.cls];
  $("step-pdf").classList.toggle("is-done", !!lib);
  $("pdf-file").closest(".step-file").classList.remove("is-pair");
  $("pdf-file").innerHTML = lib ? `${esc(lib.source)}<br>${plural(lib.types.length, "type")}, loaded ${esc(shortDate(lib.loaded))}` : "No PDF loaded";
  $("pdf-short-label").textContent = `${className(state.cls)} type sheet`;
  $("pdf-short").textContent = lib ? lib.source : "No PDF loaded";
  $("pdf-short").title = lib ? lib.source : "";
  $("pdf-btn").textContent = lib ? "Change PDF" : "Choose PDF";
  $("show-types").hidden = !lib;
  $("show-types").textContent = lib ? `View the ${lib.types.length} types` : "";
  $("show-types").href = `/types?sheet=${state.cls}`;
  $("remove-pdf").hidden = !lib;
  $("switch-class").textContent = `Switch to ${className(state.cls === "internal" ? "external" : "internal")}`;
}

async function loadLibrary(cls) {
  try {
    state.library[cls] = await api(`/api/library/${cls}`);
  } catch {
    state.library[cls] = null;
  }
}

// Reading a type sheet takes a while: a small dimension line, like the check's own, fills as the pages and then
// the types are read. The server says how far it has got.
function readingHtml(name, p) {
  const pct = p && p.total ? Math.round((100 * p.done) / p.total) : 0;
  return `<span class="read-span" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="Reading ${esc(name)}">`
    + `<span class="read-name">${esc(name)}</span>`
    + `<span class="span-line"><span class="span-fill" style="width:${pct}%"></span></span>`
    + `<span class="read-text">${esc(p?.text || "Opening the PDF…")}</span></span>`;
}

function readingSlot(cls) {
  const half = isBoth() && $("pdf-file").children[SHEETS.indexOf(cls)];
  return half ? half.querySelector("span") : $("pdf-file");
}

// show the sheet's reading progress in its slot while it lasts; returns the function that stops watching
function watchReading(cls, name) {
  let busy = false;
  const timer = setInterval(async () => {
    if (busy) return;
    busy = true;
    try {
      const p = await api(`/api/library/${cls}/progress`);
      if (p.state === "reading" && (isBoth() || cls === state.cls)) readingSlot(cls).innerHTML = readingHtml(name, p);
    } catch { /* the next tick tries again */ }
    busy = false;
  }, 300);
  return () => clearInterval(timer);
}

async function uploadPdf(file, cls = state.cls) {
  const body = new FormData();
  body.append("pdf", file);
  readingSlot(cls).innerHTML = readingHtml(file.name, null);
  const stop = watchReading(cls, file.name);
  try {
    state.library[cls] = await api(`/api/library/${cls}`, { method: "POST", body });
  } catch (err) {
    toast(`The type sheet could not be read. ${err.message}`);
  } finally {
    stop();
  }
  renderPdfSlot();
  inputsChanged();
}

// A centred yes/no window; resolves true only for the action button.
function ask(title, text, action) {
  const dialog = $("confirm");
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-ok").textContent = action;
  dialog.returnValue = "";
  dialog.showModal();
  $("confirm-cancel").focus();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true }));
}

// The type sheet is kept on this PC between sessions, so removing it is the one removal that asks first.
async function forgetPdf(cls = state.cls) {
  try {
    await api(`/api/library/${cls}`, { method: "DELETE" });
    state.library[cls] = null;
    return true;
  } catch (err) {
    toast(`The type sheet wasn't removed. ${err.message}`);
    return false;
  }
}

async function removePdf() {
  const lib = state.library[state.cls];
  if (!lib) return;
  const sure = await ask("Remove the type sheet?",
    `${lib.source} will be removed from the tool. Load the PDF again before the next ${state.cls} check.`, "Remove");
  if (sure && await forgetPdf()) toast(`${className(state.cls)} type sheet removed.`);
  renderPdfSlot();
  inputsChanged();
}

function removeClient() {
  $("client-input").value = "";
  setClient(null);
}

function removeDwgs() {
  $("dwg-input").value = "";
  $("dwg-files-input").value = "";
  setDwgs([]);
}

// Back to a fresh page: no files, no results.
function resetResults() {
  clearTimeout(state.pollTimer);
  closeDetail();
  Object.assign(state, { job: null, rows: new Map(), order: [], selected: null, spanShowsJob: false });
  $("results").hidden = true;
  $("download").hidden = true;
  $("review-panel").hidden = true;
  $("intro").hidden = false;
  $("steps").classList.remove("is-compact");
  document.body.classList.remove("has-results");
  $("grid-body").innerHTML = "";
}

async function clearAll() {
  const sheets = (isBoth() ? SHEETS : [state.cls]).filter((c) => state.library[c]);
  const parts = [sheets.length && `the ${sheets.join(" and ")} type sheet${sheets.length > 1 ? "s" : ""}`,
    state.client && "the client list", state.dwgs.length && "the drawings",
    state.existing && "the existing report", state.job && "the results"].filter(Boolean);
  if (!parts.length) return;
  if (!await ask("Clear everything?", `This removes ${listJoin(parts)}.`, "Clear all")) return;
  for (const c of sheets) {
    if (!await forgetPdf(c)) return;
  }
  resetResults();
  removeClient();
  removeDwgs();
  setExisting(null);
  state.nameEdited = false;
  syncReportName();
  renderPdfSlot();
  inputsChanged();
  window.scrollTo({ top: 0 });
}

function setClient(file) {
  state.client = file;
  $("client-file").textContent = file ? file.name : "No list chosen";
  $("client-short").textContent = file ? file.name : "No list chosen";
  $("client-short").title = file ? file.name : "";
  $("client-btn").textContent = file ? "Change list" : "Choose Excel";
  $("remove-client").hidden = !file;
  $("step-client").classList.toggle("is-done", !!file);
  $("project").textContent = file ? projectFrom(file.name) : "Not set yet";
  state.clientCheck = null;
  syncReportName();
  renderClientNote();
  inputsChanged();
  if (file) checkClient(file);
}

// Ask the server what the list holds, mainly whether it marks every tag Internal or External.
async function checkClient(file) {
  const body = new FormData();
  body.append("client", file);
  try {
    const result = await api("/api/client-check", { method: "POST", body });
    if (state.client === file) state.clientCheck = result;
  } catch (err) {
    if (state.client === file) state.clientCheck = { error: err.message };
  }
  renderClientNote();
  inputsChanged();
}

function renderClientNote() {
  const c = state.clientCheck;
  let text = "", warn = false;
  const template = false;
  if (state.client && c?.error) {
    text = `This list can't be read. ${c.error}`;
    warn = true;
  } else if (state.client && c && isBoth()) {
    if (!c.has_sheet) {
      text = "Each drawing is checked against both type sheets; the sheet its type fits is the one it's measured with.";
    } else if (c.missing_count) {
      text = `${c.sheet_header} column found. ${plural(c.missing_count, "tag has", "tags have")} no Internal or ` +
        "External value there: for those, the drawing decides.";
    } else {
      text = `${c.sheet_header} column found: ${c.counts.internal} internal and ${c.counts.external} external tags. ` +
        "A drawing that fits the other sheet is flagged.";
    }
  } else if (state.client && c?.has_sheet) {
    text = `This list marks tags Internal or External. Only its ${c.counts[state.cls]} ${state.cls} tags are ` +
      "checked with this sheet; choose Both to check them all.";
  }
  $("client-note").hidden = !text;
  $("client-note").classList.toggle("is-warning", warn);
  $("client-note-text").textContent = text;
  $("client-template").hidden = !template;
}

// The client list back with a Sheet column (a drop-down) and the rows to fill highlighted.
async function downloadTemplate() {
  const body = new FormData();
  body.append("client", state.client);
  try {
    const res = await fetch("/api/client-template", { method: "POST", body });
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = `${state.client.name.replace(/\.[^.]+$/, "")} - with Sheet column.xlsx`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    toast("Fill in Internal or External in the highlighted rows, save, then choose the list again.", "info");
  } catch (err) {
    toast(`The copy wasn't made. ${err.message}`);
  }
}

function setDwgs(files) {
  state.dwgs = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".dwg"));
  const n = state.dwgs.length;
  const folder = state.dwgs[0]?.webkitRelativePath?.split("/")[0];
  const empty = files.length ? "No .dwg files in that folder" : "No folder chosen";
  $("dwg-file").innerHTML = n ? `${plural(n, "drawing")}${folder ? `<br>in ${esc(folder)}` : ""}` : empty;
  $("dwg-short").textContent = n ? (folder ? `${n} in ${folder}` : plural(n, "drawing")) : empty;
  $("dwg-short").title = folder || "";
  $("dwg-btn").textContent = n ? "Change folder" : "Choose folder";
  $("remove-dwg").hidden = !n;
  $("step-dwg").classList.toggle("is-done", n > 0);
  inputsChanged();
}

function setExisting(file) {
  state.existing = file;
  $("existing-file").textContent = file ? file.name : "";
  $("existing-file").hidden = !file;
  $("existing-link").textContent = file ? "Adding to:" : "Add to an existing report";
  $("clear-existing").hidden = !file;
  if (!file) $("existing-input").value = "";
  updateRunButton();
}

function setSpan(tone, pct, text, error = false) {
  $("span").className = `span ${tone}`;
  $("span").setAttribute("aria-valuenow", String(pct));
  $("span-fill").style.width = `${pct}%`;
  $("span-text").textContent = text;
  $("span-text").classList.toggle("is-error", error);
}

function updateRunButton() {
  const sheets = isBoth() ? SHEETS : [state.cls];
  const missing = [];
  sheets.forEach((c) => {
    if (!state.library[c]) missing.push(isBoth() ? `the ${c} type sheet` : "the type sheet");
  });
  if (!state.client) missing.push("the client list");
  if (!state.dwgs.length) missing.push("the drawings");
  const hasReader = !!state.status?.console;
  const reading = isBoth() && state.client && !state.clientCheck;
  $("run").disabled = missing.length > 0 || isRunning() || !hasReader || reading;
  const anything = sheets.some((c) => state.library[c]) || state.client || state.dwgs.length || state.existing || state.job;
  $("clear-all").hidden = !anything || isRunning();
  if (state.spanShowsJob) return;
  if (!hasReader) setSpan("is-idle", 0, "DWG TrueView or AutoCAD is needed to open drawings", true);
  else if (missing.length) setSpan("is-idle", 0, `Choose ${listJoin(missing)}`);
  else if (reading) setSpan("is-idle", 0, "Reading the client list…");
  else setSpan("is-idle", 0, `${plural(state.dwgs.length, "drawing")} ready to check`);
}

/* ---------- running ---------- */

async function startRun() {
  const body = new FormData();
  body.append("support_class", state.cls);
  body.append("report_name", reportName());
  body.append("client", state.client);
  state.dwgs.forEach((f) => body.append("dwgs", f, f.name));
  if (state.existing && !isBoth()) body.append("existing", state.existing);

  state.rows.clear();
  state.order = [];
  state.jobDwgs = state.dwgs;   // where each checked drawing came from, even if the files are changed later
  closeDetail();
  $("run").disabled = true;
  state.spanShowsJob = true;
  setSpan("is-idle", 0, `Sending ${plural(state.dwgs.length, "drawing")}…`);
  try {
    const { id } = await api("/api/jobs", { method: "POST", body });
    state.job = { id, state: "queued", support_class: state.cls };
    $("intro").hidden = true;
    $("steps").classList.add("is-compact");
    document.body.classList.add("has-results");
    $("results").hidden = false;
    $("download").hidden = true;
    poll(0);
  } catch (err) {
    toast(`The check did not start. ${err.message}`);
    state.job = null;
    state.spanShowsJob = false;
    updateRunButton();
  }
}

async function poll(since) {
  clearTimeout(state.pollTimer);
  let snap;
  try {
    snap = await api(`/api/jobs/${state.job.id}?since=${since}`);
  } catch (err) {
    toast(`Lost contact with the checker. ${err.message}`);
    return;
  }
  state.job = snap;
  if (snap.state === "done" || snap.state === "failed") {
    state.order = snap.rows.map((r) => r.tag);
    state.rows = new Map(snap.rows.map((r) => [r.tag, r]));
  } else {
    snap.rows.forEach((r) => { if (!state.rows.has(r.tag)) state.order.push(r.tag); state.rows.set(r.tag, r); });
  }
  renderOutcome();
  renderTable();
  updateRunButton();
  if (snap.state === "queued" || snap.state === "running") {
    state.pollTimer = setTimeout(() => poll(snap.next), 600);
  } else if (snap.state === "done") {
    $("download").hidden = false;
    syncReportName();
    loadReview();
  } else {
    toast(`The check stopped: ${snap.error}`);
  }
}

// How a tag the tool held back got into the report, for a second look (the report's FIXED IN REVIEW column).
function fixedHow(r) {
  const notes = r.notes.join(" | ");
  if (r.confidence !== "confirmed") return notes.includes("measured as taught") ? "By a taught rule" : "";
  if (notes.includes("views lined up in the review")) return "Views lined up";
  if (notes.includes("edges clicked in the review")) return "Lengths picked";
  return "Values confirmed";
}

function groupCounts() {
  const counts = { all: 0, measured: 0, mismatch: 0, manual: 0, nodwg: 0, skipped: 0, fixed: 0 };
  state.rows.forEach((r) => {
    const g = STATUS[r.status]?.group;
    if (g) counts[g] += 1;
    if (inReport(r) && fixedHow(r)) counts.fixed += 1;
  });
  counts.all = state.order.length - counts.skipped;   // unique and other-sheet tags aren't counted
  return counts;
}

const inReport = TagView.inReport;

function renderProgress(job) {
  if (!state.spanShowsJob) return;
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  if (job.state === "queued") {
    setSpan("is-idle", 0, job.queued_behind ? `Waiting for ${plural(job.queued_behind, "other check")}` : "Starting");
  } else if (job.state === "failed") {
    setSpan("is-idle", 0, "Stopped", true);
  } else if (job.state === "running") {
    setSpan("is-running", pct, `${job.done} of ${job.total} tags checked`);
  } else {
    setSpan("is-done", 100, `${plural(job.total, "tag")} checked in ${job.elapsed} s`);
  }
}

function renderOutcome() {
  const job = state.job;
  renderProgress(job);
  $("wrong-sheet").hidden = true;

  if (job.state === "queued") {
    $("summary").textContent = "Starting…";
    $("subsummary").textContent = "";
    return;
  }
  if (job.state === "failed") {
    $("summary").textContent = "The check stopped before it finished.";
    $("subsummary").textContent = job.error;
    return;
  }

  const c = groupCounts();
  const rows = [...state.rows.values()];
  const manual = c.manual ? `${c.manual} for manual work` : "none for manual work";
  if (job.state === "running") {
    $("summary").textContent = "Opening and measuring drawings…";
    $("subsummary").textContent = c.mismatch || c.manual ? `So far: ${plural(c.mismatch, "type mismatch", "type mismatches")}, ${manual}.` : "";
    return;
  }

  const mismatches = rows.filter((r) => r.status === "TYPE MISMATCH");
  const parts = [];
  if (mismatches.length && mismatches.length <= 3) {
    parts.push(...mismatches.map((r) =>
      `<span class="bad"><button type="button" class="tag-link" data-tag="${esc(r.tag)}">${esc(r.tag)}</button> is Type ${esc(r.dwg_type)}, not ${esc(r.client_type)}.</span>`));
  } else if (mismatches.length) {
    parts.push(`<span class="bad">${mismatches.length} drawings are a different type from the client list.</span>`);
  }
  const wrongSheet = rows.filter((r) => r.status === "WRONG SHEET").length;
  if (wrongSheet) parts.push(`<span class="bad">${plural(wrongSheet, "tag is", "tags are")} listed under the wrong type sheet.</span>`);
  const notInList = rows.filter((r) => r.status === "DWG NOT IN LIST").length;
  if (notInList) parts.push(`<span class="bad">${plural(notInList, "drawing isn't", "drawings aren't")} in the client list.</span>`);
  const otherManual = c.manual - wrongSheet - notInList;   // manual work too, but already said
  if (otherManual) parts.push(`<span>${plural(otherManual, wrongSheet ? "other tag needs" : "tag needs", wrongSheet ? "other tags need" : "tags need")} manual work.</span>`);
  if (c.nodwg) parts.push(`<span>${plural(c.nodwg, "tag has", "tags have")} no drawing in the folder.</span>`);
  $("summary").innerHTML = parts.length ? parts.join(" ") : `All ${plural(c.measured, "drawing")} measured.`;
  $("subsummary").textContent =
    `${c.measured} measured, ${plural(c.mismatch, "type mismatch", "type mismatches")}, ${manual}` +
    (c.nodwg ? `, ${c.nodwg} without a drawing` : "") +
    (c.skipped ? `; ${c.skipped} not counted (unique supports).` : ".");

  // One client report per type sheet, as they are sent to the client; a sheet no tag was checked against has none.
  const used = SHEETS.filter((s) => rows.some((r) => r.sheet === s));
  const both = job.support_class === BOTH && used.length !== 1;
  const only = job.support_class === BOTH && used.length === 1 ? used[0] : "";
  $("dl-single").hidden = both;
  $("dl-both").hidden = !both;
  $("download").classList.toggle("is-both", both);
  state.onlySheet = only;
  if (only) {
    $("report-name").placeholder = defaultReportName(only);
    if (!state.nameEdited) $("report-name").value = defaultReportName(only);
  }
  const reportOf = (sheet) => rows.filter((r) => inReport(r) && (!sheet || r.sheet === sheet)).length;
  const notes = both
    ? [SHEETS.map((s) => `The ${s} report has ${plural(reportOf(s), "tag")}.`).join(" ")]
    : [`The ${only ? `${only} ` : ""}report has ${plural(reportOf(only), "tag")}.`];
  if (mismatches.some(inReport)) notes.push("Type mismatches are entered under the drawing's type.");
  if (c.fixed) notes.push(`${plural(c.fixed, "tag was", "tags were")} fixed in the review: in the report, marked in a FIXED IN REVIEW column after Z for a recheck (delete the column before sending).`);
  if (c.manual || c.nodwg) notes.push(`Tags for manual work${c.nodwg ? " or without a drawing" : ""} are left out and listed on the QC sheet.`);
  $("dl-note").textContent = notes.join(" ");
  $("dl-note").classList.remove("is-warning");
  renderSheetHint(job.sheet_hint);
  renderListMismatch(job.list_match);
}

// Not one drawing is in the client list: the folder and the list are from different sets of supports.
function renderListMismatch(match) {
  if (!match || !match.drawings || match.in_list) return;
  const all = match.drawings === 1 ? "The drawing isn't" : `None of the ${match.drawings} drawings are`;
  $("summary").innerHTML = `<span class="bad">${all} in the client list.</span>`;
  $("subsummary").textContent =
    `The client list has ${plural(match.listed, "tag")}, named like ${match.list_example}; the drawings are named like ${match.drawing_example}. ` +
    "The drawings folder and the client list are for different supports. Get the matching folder or list, use Change folder or Change list, then run the check again.";
  $("dl-note").textContent = "Nothing to report yet: none of the drawings are in the client list.";
  $("dl-note").classList.add("is-warning");
}

// Most drawings aren't the type the client list says: the wrong type sheet was probably chosen.
function renderSheetHint(hint) {
  $("wrong-sheet").hidden = !hint;
  if (!hint) return;
  const here = className(hint.class), there = className(hint.other);
  const { agree, drawings: n, other_agree: otherAgree } = hint;
  const onHere = `Only ${agree} of ${n} drawings are the type the client list gives them on the ${here} sheet`;
  let fix = null;
  if (otherAgree != null && otherAgree * 2 > n) {
    $("summary").innerHTML = `<span class="bad">These tags belong to the ${there} type sheet, not the ${here} one.</span>`;
    $("wrong-sheet-text").textContent = `${onHere}; on the ${there} sheet, ${otherAgree} of ${n} are. The results below were checked against the wrong sheet.`;
    fix = { label: `Check again with the ${there} sheet`, run: true };
  } else if (otherAgree != null) {
    $("summary").innerHTML = `<span class="bad">These tags don't fit the ${here} or the ${there} type sheet.</span>`;
    $("wrong-sheet-text").textContent = `${onHere}, and ${otherAgree} of ${n} on the ${there} sheet. Check that the client list and the drawings belong to the same job.`;
  } else {
    $("summary").innerHTML = `<span class="bad">These tags may not belong to the ${here} type sheet.</span>`;
    $("wrong-sheet-text").textContent = `${onHere}. If they are ${there.toLowerCase()} supports, load the ${there} type sheet and check again.`;
    fix = { label: `Switch to the ${there} sheet`, run: false };
  }
  $("subsummary").textContent = "";
  $("wrong-sheet-fix").hidden = !fix;
  if (fix) {
    $("wrong-sheet-fix").textContent = fix.label;
    $("wrong-sheet-fix").onclick = () => {
      setClass(hint.other);
      if (fix.run && !$("run").disabled) startRun();
      else window.scrollTo({ top: 0, behavior: "smooth" });
    };
  }
  $("dl-note").textContent = `Check the type sheet before sending this report: it was made with the ${here} sheet, which these tags don't fit.`;
  $("dl-note").classList.add("is-warning");
}

/* ---------- table ---------- */

function letterColumns() {
  const letters = new Set(["A"]);
  state.rows.forEach((r) => Object.keys(r.dims).forEach((l) => letters.add(l)));
  return [...letters].sort();
}

function reason(r) {
  switch (r.status) {
    case "TYPE MISMATCH": return `Listed as Type ${r.client_type}, drawing is Type ${r.dwg_type}`;
    case "NOT RECOGNISED": return r.notes[0]?.startsWith("Matches no type") ? r.notes[0] : "No type on the sheet matches this drawing";
    case "TYPE NOT ON SHEET": return `Type ${r.client_type} isn't on the type sheet`;
    case "NO DWG": return "No DWG for this tag in the folder";
    case "DWG NOT IN LIST": return r.notes[0] || "This tag isn't in the client list";
    case "UNIQUE – SKIPPED": return r.notes[0] || "Unique support";
    case "OK": return "";
    default: return r.notes[0] || "";
  }
}

function visibleTags() {
  const q = state.query.trim().toUpperCase();
  return state.order.filter((tag) => {
    const r = state.rows.get(tag);
    if (q && !tag.toUpperCase().includes(q)) return false;
    const group = STATUS[r.status]?.group;
    if (state.filter === "fixed") return inReport(r) && !!fixedHow(r);
    return state.filter === "all" ? group !== "skipped" : group === state.filter;
  });
}

function renderTable() {
  const has = state.order.length > 0;
  $("toolbar").hidden = !has;
  $("table-wrap").hidden = !has;
  if (!has) return;

  const counts = groupCounts();
  document.querySelectorAll(".filters button").forEach((b) => {
    const c = b.querySelector(".count");
    c.textContent = counts[b.dataset.filter];
    c.classList.toggle("has", counts[b.dataset.filter] > 0);
  });

  const letters = letterColumns();
  const both = jobClass() === BOTH;
  const fixedCol = counts.fixed > 0;
  $("grid-head").innerHTML = [
    '<th scope="col">Sl.No</th>', '<th scope="col">Tag number</th>', both ? '<th scope="col">Sheet</th>' : "",
    '<th scope="col">Listed type</th>',
    '<th scope="col">Drawing type</th>', '<th scope="col">Result</th>',
    fixedCol ? '<th scope="col">Fixed in review</th>' : "",
    ...letters.map((l) => `<th scope="col" class="letter">${l}</th>`), '<th scope="col" class="note">Note</th>',
    '<th scope="col">Drawing</th>',
  ].join("");

  const all = visibleTags();
  $("no-rows").hidden = all.length > 0;
  const size = state.pageSize || all.length || 1;
  const pages = Math.max(1, Math.ceil(all.length / size));
  state.page = Math.min(state.page || 0, pages - 1);
  const tags = all.slice(state.page * size, state.page * size + size);
  renderPager(all.length, pages);
  saveTagList();   // a tag window steps through what the table shows
  $("grid-body").innerHTML = tags.map((tag) => {
    const r = state.rows.get(tag);
    const st = STATUS[r.status] || { label: r.status, tone: "muted" };
    const diff = r.dwg_type != null && r.client_type != null && r.dwg_type !== r.client_type;
    const rowClass = st.group === "mismatch" ? "is-mismatch" : st.group === "manual" || st.group === "nodwg" ? "is-manual" : "";
    return `<tr data-tag="${esc(tag)}" tabindex="0" aria-selected="${tag === state.selected}" class="${rowClass}">
      <td class="muted">${esc(r.sl_no ?? "")}</td>
      <td class="tag">${esc(tag)}</td>
      ${both ? `<td>${esc(className(r.sheet))}</td>` : ""}
      <td>${esc(r.client_type ?? "")}</td>
      <td class="${diff ? "type-diff" : ""}">${esc(r.dwg_type ?? "")}</td>
      <td><span class="status ${st.tone}">${esc(st.label)}</span></td>
      ${fixedCol ? `<td>${inReport(r) && fixedHow(r) ? `<span class="status fixed">${esc(fixedHow(r))}</span>` : ""}</td>` : ""}
      ${letters.map((l) => `<td ${r.exact[l] != null ? `title="Exact ${esc(r.exact[l])} mm"` : ""}>${esc(r.dims[l] ?? "")}</td>`).join("")}
      <td class="notes" title="${esc(r.notes.join("\n"))}"><div class="note-text">${esc(reason(r))}</div></td>
      <td>${r.has_drawing ? `<button type="button" class="open-dwg" data-tag="${esc(tag)}" title="Open ${esc(tag)}.dwg in AutoCAD">Open</button>` : ""}</td>
    </tr>`;
  }).join("");
}

// Pages of rows under the table: long batches stay quick to scroll and to find your place in.
function renderPager(count, pages) {
  const size = state.pageSize || count;
  $("pager").hidden = count <= 50;
  const from = count ? state.page * size + 1 : 0;
  $("pager-text").textContent = `${from}–${Math.min(count, (state.page + 1) * size)} of ${count}`;
  $("pager-prev").disabled = state.page <= 0;
  $("pager-next").disabled = state.page >= pages - 1;
}

function goPage(delta) {
  state.page = Math.max(0, (state.page || 0) + delta);
  renderTable();
  $("toolbar").scrollIntoView({ block: "start", behavior: "smooth" });
}

/* ---------- tag detail ---------- */

// The chosen file a tag's drawing came from (its name contains the tag, as the server matches them).
function sourceFile(tag) {
  const key = tag.toUpperCase();
  return (state.jobDwgs || []).find((f) => f.name.replace(/\.dwg$/i, "").toUpperCase() === key)
    || (state.jobDwgs || []).find((f) => f.name.toUpperCase().includes(key));
}

async function openDrawing(tag) {
  try {
    const { opened } = await api(`/api/jobs/${state.job.id}/open/${encodeURIComponent(tag)}`, { method: "POST" });
    toast(`Opening ${opened}. It's a read-only copy; edit the original in its own folder.`, "info");
  } catch (err) {
    toast(`The drawing didn't open. ${err.message}`);
  }
}

// The tag in a window of its own (/tag), stepping through the tags the table shows. One window, reused.
function openTagWindow(tag) {
  saveTagList();
  const win = window.open(`/tag?job=${encodeURIComponent(state.job.id)}&tag=${encodeURIComponent(tag)}`, "support-takeoff-tag");
  if (!win) { toast("The browser blocked the new window. Allow pop-ups for this page and try again."); return; }
  win.focus();
  closeDetail();
}

const FILTER_NAMES = { all: "All counted", measured: "Measured", mismatch: "Type mismatch", manual: "Manual work",
  nodwg: "No drawing", fixed: "Fixed in review", skipped: "Unique, not counted" };

function saveTagList() {
  if (state.job?.state !== "done") return;
  const name = FILTER_NAMES[state.filter] + (state.query.trim() ? `, matching "${state.query.trim()}"` : "");
  TagView.saveList(state.job.id, { name, tags: visibleTags() });
}

function closeDetail() {
  if ($("detail").open) $("detail").close();
}

function onDetailClosed() {
  state.selected = null;
  document.querySelectorAll("#grid-body tr").forEach((tr) => tr.setAttribute("aria-selected", "false"));
  state.lastRow?.focus();
}

function rowFor(tag) {
  return document.querySelector(`#grid-body tr[data-tag="${CSS.escape(tag)}"]`);
}

function renderStepButtons() {
  const tags = visibleTags();
  const i = tags.indexOf(state.selected);
  $("d-prev").disabled = i <= 0;
  $("d-next").disabled = i < 0 || i >= tags.length - 1;
}

function stepDetail(delta) {
  const tags = visibleTags();
  const at = tags.indexOf(state.selected) + delta;
  const next = tags[at];
  if (!next || tags.indexOf(state.selected) < 0) return;
  // stepping past the end of a page turns the page
  const size = state.pageSize || tags.length;
  if (Math.floor(at / size) !== state.page) {
    state.page = Math.floor(at / size);
    renderTable();
  }
  const row = rowFor(next);
  row?.scrollIntoView({ block: "nearest" });
  selectRow(next, row);
}

async function selectRow(tag, fromRow) {
  const r = state.rows.get(tag);
  if (!r) return;
  state.selected = tag;
  if (fromRow) state.lastRow = fromRow;
  document.querySelectorAll("#grid-body tr").forEach((tr) => tr.setAttribute("aria-selected", String(tr.dataset.tag === tag)));
  const dialog = $("detail");
  if (!dialog.open) {
    dialog.showModal();
    $("d-tag").focus();
  }
  dialog.scrollTop = 0;
  $("d-tag").textContent = tag;

  const [tone, text] = TagView.verdictText(r, sheetOf(r));
  $("d-verdict").className = `verdict ${tone}`;
  $("d-verdict").textContent = text;
  const source = sourceFile(tag);
  $("d-file").textContent = source ? `File: ${(source.webkitRelativePath || source.name).replaceAll("/", "\\")}` : "";
  $("d-open").hidden = !r.has_drawing;
  $("d-dims").innerHTML = TagView.dims(r);

  const figs = TagView.figures(r, { sheet: sheetOf(r), both: jobClass() === BOTH, library: state.library, svgId: "d-svg" });
  $("d-figures").innerHTML = figs.join("") +
    (figs.length ? '<p class="zoom-hint">Scroll on a picture to zoom · drag to move · double-click to fit</p>' : "");
  $("d-figures").querySelectorAll(".zoom").forEach(zoomable);

  const how = TagView.how(r);
  $("d-how").hidden = !how;
  $("d-how").open = false;
  $("d-how-body").innerHTML = how;
  renderStepButtons();

  if (r.has_drawing) {
    try {
      const svg = await api(`/api/jobs/${state.job.id}/drawing/${encodeURIComponent(tag)}.svg`);
      if (state.selected === tag) $("d-svg").innerHTML = svg;
    } catch (err) {
      if (state.selected === tag) $("d-svg").innerHTML = `<span class="msg">${esc(err.message)}</span>`;
    }
  }
}

/* ---------- review: what the tool held back, one look per group ---------- */

// Each group opens on a page of its own (/review), with room for the sheet and the drawing side by side.
const reviewChannel = "BroadcastChannel" in window ? new BroadcastChannel("support-takeoff") : null;
let reviewGroups = [];

async function loadReview() {
  if (state.job?.state !== "done") { $("review-panel").hidden = true; return; }
  try { reviewGroups = (await api(`/api/jobs/${state.job.id}/review`)).groups; } catch { reviewGroups = []; }
  renderReviewPanel();
}

function renderReviewPanel() {
  const total = reviewGroups.reduce((n, g) => n + g.tags.length, 0);
  $("review-panel").hidden = !total;
  if (!total) return;
  $("review-lead").textContent = `The tool held back ${plural(total, "tag")}, in ${plural(reviewGroups.length, "group")}. ` +
    "Open a group to check its lengths against the sheet, or mark the sides once and the tool measures the rest that way.";
  $("review-groups").innerHTML = reviewGroups.map((g) => `
    <a class="rv-group" href="/review?job=${encodeURIComponent(state.job.id)}&group=${encodeURIComponent(g.id)}" target="_blank" rel="opener">
      <span class="rv-g-count">${g.tags.length}</span>
      <span class="rv-g-type">${jobClass() === BOTH ? `${esc(className(g.sheet))} ` : ""}Type ${esc(g.type ?? "?")}</span>
      <span class="rv-g-why">${esc(g.text)}</span>
    </a>`).join("");
}

// Confirmed or re-measured on a review page: show the new results here too.
async function refreshJob() {
  if (state.job?.state !== "done") return;
  const snap = await api(`/api/jobs/${state.job.id}`);
  state.job = snap;
  state.order = snap.rows.map((r) => r.tag);
  state.rows = new Map(snap.rows.map((r) => [r.tag, r]));
  renderOutcome();
  renderTable();
  await loadReview();
}

function wireReview() {
  reviewChannel?.addEventListener("message", () => refreshJob().catch(() => {}));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshJob().catch(() => {}); });
}

/* ---------- downloads ---------- */

// `sheet`: which sheet's report, when the run covered both.
function download(kind, sheet = "") {
  const name = reportName(sheet);
  if (!sheet && kind !== "client" && jobClass() === BOTH) sheet = state.onlySheet;   // both sheets loaded, tags on one
  const a = document.createElement("a");
  a.href = `/api/jobs/${state.job.id}/download/${kind}?name=${encodeURIComponent(name)}` +
    (sheet ? `&sheet=${sheet}` : "");
  a.download = "";
  document.body.append(a);
  a.click();
  a.remove();
}

/* ---------- wiring ---------- */

// A click on the dimmed backdrop lands on the dialog element itself.
function closeOnBackdrop(dialog) {
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
}

function wire() {
  wireReview();
  document.querySelectorAll(".segmented button").forEach((b) => b.addEventListener("click", () => setClass(b.dataset.class)));
  $("switch-class").addEventListener("click", () => setClass(state.cls === "internal" ? "external" : "internal"));
  $("report-name").addEventListener("input", (e) => { state.nameEdited = e.target.value.trim() !== ""; });
  document.querySelectorAll(".report-input").forEach((input) => input.addEventListener("input", () => {
    input.dataset.edited = input.value.trim() ? "1" : "";
  }));
  $("pdf-input").addEventListener("change", (e) => { if (e.target.files[0]) uploadPdf(e.target.files[0]); e.target.value = ""; });
  document.querySelectorAll(".pdf-input-class").forEach((input) => input.addEventListener("change", (e) => {
    if (e.target.files[0]) uploadPdf(e.target.files[0], input.dataset.class);
    e.target.value = "";
  }));
  // Cleared after reading, so choosing the same file again after editing it is noticed.
  $("client-input").addEventListener("change", (e) => { if (e.target.files[0]) setClient(e.target.files[0]); e.target.value = ""; });
  $("client-template").addEventListener("click", downloadTemplate);
  $("dwg-input").addEventListener("change", (e) => setDwgs(e.target.files));
  $("dwg-files-input").addEventListener("change", (e) => setDwgs(e.target.files));
  $("existing-input").addEventListener("change", (e) => setExisting(e.target.files[0] || null));
  $("clear-existing").addEventListener("click", () => setExisting(null));
  $("run").addEventListener("click", startRun);
  $("remove-pdf").addEventListener("click", removePdf);
  $("remove-client").addEventListener("click", removeClient);
  $("remove-dwg").addEventListener("click", removeDwgs);
  $("clear-all").addEventListener("click", clearAll);
  $("confirm-ok").addEventListener("click", () => $("confirm").close("ok"));
  $("confirm-cancel").addEventListener("click", () => $("confirm").close("cancel"));
  closeOnBackdrop($("confirm"));
  $("d-close").addEventListener("click", closeDetail);
  $("d-window").addEventListener("click", () => { if (state.selected) openTagWindow(state.selected); });
  $("d-prev").addEventListener("click", () => stepDetail(-1));
  $("d-next").addEventListener("click", () => stepDetail(1));
  $("detail").addEventListener("close", onDetailClosed);
  $("detail").addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); stepDetail(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); stepDetail(1); }
  });
  closeOnBackdrop($("detail"));
  document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => {
    state.filter = b.dataset.filter;
    state.page = 0;
    document.querySelectorAll(".filters button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    renderTable();
  }));
  $("search").addEventListener("input", (e) => { state.query = e.target.value; state.page = 0; renderTable(); });
  $("pager-prev").addEventListener("click", () => goPage(-1));
  $("pager-next").addEventListener("click", () => goPage(1));
  $("pager-size").addEventListener("change", (e) => { state.pageSize = Number(e.target.value); state.page = 0; renderTable(); });
  $("d-open").addEventListener("click", () => { if (state.selected) openDrawing(state.selected); });
  $("grid-body").addEventListener("click", (e) => {
    const open = e.target.closest(".open-dwg");
    if (open) { openDrawing(open.dataset.tag); return; }
    const tr = e.target.closest("tr");
    if (tr) selectRow(tr.dataset.tag, tr);
  });
  $("grid-body").addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr");
    if (!tr || e.target.closest(".open-dwg")) return;   // the Open button handles its own keys
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectRow(tr.dataset.tag, tr); }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      (e.key === "ArrowDown" ? tr.nextElementSibling : tr.previousElementSibling)?.focus();
    }
  });
  $("summary").addEventListener("click", (e) => {
    const b = e.target.closest(".tag-link");
    if (!b) return;
    const row = rowFor(b.dataset.tag);
    row?.scrollIntoView({ block: "center" });
    selectRow(b.dataset.tag, row);
  });
  document.querySelectorAll(".dl").forEach((b) => b.addEventListener("click", () => download(b.dataset.kind, b.dataset.sheet || "")));
}

async function init() {
  wire();
  // after an update the saved type sheets are read again before the page can use them: show that too
  const stops = SHEETS.map((c) => watchReading(c, "the saved type sheet"));
  try {
    state.status = await api("/api/status");
  } catch (err) {
    toast(`The checker is not responding. ${err.message}`);
  } finally {
    stops.forEach((stop) => stop());
  }
  renderConsole();
  await Promise.all(["internal", "external"].map(loadLibrary));
  setClass(state.cls);
}

init();
