"use strict";

// One group of tags the check held back, on a page of its own (opened from "Needs your eye" on the results):
// check the tool's lengths and confirm them into the report, or pick the right lengths once.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const params = new URLSearchParams(location.search);
const JOB = params.get("job");
const GROUP = params.get("group");
const changed = "BroadcastChannel" in window ? new BroadcastChannel("support-takeoff") : null;

const st = { group: null, tags: [], rows: new Map(), letters: [], checked: new Set(), tag: null,
             offers: [], assign: {}, active: null, hover: null, typeInfo: null,
             fix: null, wanted: {}, manual: {},     // fix the sides: the line-up shown, letters placed, set by hand
             view: "all" };                         // the cards shown: "all", or "auto" (fixed by auto confirm)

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
  toastTimer = setTimeout(() => { el.hidden = true; }, 8000);
}

const inReport = (r) => r && (r.status === "OK" || (r.status === "TYPE MISMATCH" && r.confidence !== "check"));
const hasDims = (tag) => Object.keys(st.rows.get(tag)?.dims || {}).length > 0;
// in the report by "Confirm all", not looked at one by one: greyed, and can be opened to look at
const autoConfirmed = (tag) => { const r = st.rows.get(tag); return !!r?.auto_confirmed && inReport(r); };

/* ---------- loading (zoom and pan: zoom.js) ---------- */

function sheetImg(retry = true) {
  const g = st.group;
  const src = `/api/library/${g.sheet}/type_${g.type}/large.png`;
  return `<img src="${src}" alt="Type ${esc(g.type)} on the type sheet" draggable="false"${retry
    ? ` onerror="if(!this.dataset.r){this.dataset.r=1;setTimeout(()=>{this.src='${src}?r='+Date.now()},2500)}"` : ""}>`;
}

async function loadRows() {
  const snap = await api(`/api/jobs/${JOB}`);
  st.rows = new Map(snap.rows.map((r) => [r.tag, r]));
}

async function init() {
  ["check-pdf", "pick-pdf", "pick-dwg"].forEach((id) => zoomable($(id)));
  if (!JOB || !GROUP) { $("rp-title").textContent = "Open this page from the results"; return; }
  try {
    const [{ groups }] = await Promise.all([api(`/api/jobs/${JOB}/review?done=1`), loadRows()]);
    st.group = groups.find((g) => g.id === GROUP);
    if (!st.group) {
      $("rp-title").textContent = "This group is done";
      $("rp-why").textContent = "Its tags are in the report, or the check was run again. Go back to the results.";
      $("foot-check").hidden = true;
      return;
    }
    const lib = st.group.sheet ? await api(`/api/library/${st.group.sheet}`).catch(() => null) : null;
    st.typeInfo = lib?.types.find((t) => t.type === st.group.type) || null;
  } catch (err) {
    $("rp-title").textContent = "The results are no longer open";
    $("rp-why").textContent = `${err.message}. Run the check again, then open the group from "Needs your eye".`;
    return;
  }
  const g = st.group;
  st.tags = [...g.tags];
  st.letters = st.typeInfo?.dims?.length ? st.typeInfo.dims
    : [...new Set(st.tags.flatMap((t) => Object.keys(st.rows.get(t)?.dims || {})))].sort();
  if (!st.letters.length) st.letters = ["A"];
  st.checked = new Set(st.tags.filter(hasDims));
  document.title = `Type ${g.type}: ${g.tags.length} tags – Support Take-off`;
  $("rp-why").textContent = g.kind === "lookalike"
    ? `${g.text}. If these are Type ${g.type} and their lengths are right, confirm them.`
    : `${g.text}.`;
  $("check-cap").innerHTML = `<strong>Type ${esc(g.type ?? "?")}</strong> on the sheet`;
  $("check-pdf").innerHTML = sheetImg();
  $("pick-pdf-cap").innerHTML = `<strong>Type ${esc(g.type ?? "?")}</strong> on the sheet`;
  $("pick-pdf").innerHTML = sheetImg();
  if (!g.sheet || g.type == null) {
    const none = '<span class="msg">This drawing matches no type on the type sheets</span>';
    $("check-pdf").innerHTML = none;
    $("pick-pdf").innerHTML = none;
    $("check-cap").innerHTML = $("pick-pdf-cap").innerHTML = "<strong>No type</strong> on the sheets";
  }
  if (g.kind === "notype") {
    $("unique").hidden = false;
    st.checked = new Set(st.tags);   // ticked for marking unique; a tag measured by hand is confirmed the same way
  }
  renderTitle();
  renderCards();
  renderForget();
}

// A wrong lesson can be undone: what was taught for this type is forgotten, and the sheet's arrows apply again.
async function renderForget() {
  const g = st.group;
  try {
    const { sheets } = await api("/api/taught");
    const taught = (sheets[g.sheet] || []).find((t) => t.type === g.type);
    $("forget").hidden = !taught;
    if (taught) $("forget").textContent = `Forget what was taught for Type ${g.type}`;
  } catch { $("forget").hidden = true; }
}

async function forgetTaught() {
  const g = st.group;
  if (!confirm(`Forget everything taught for ${g.sheet} Type ${g.type}? Its letters are then measured from the sheet's arrows again, from the next check on.`)) return;
  try {
    await api(`/api/taught/${g.sheet}/${g.type}`, { method: "DELETE" });
    toast(`Forgotten. Run the check again to measure Type ${g.type} from the sheet's arrows.`, "info");
    renderForget();
  } catch (err) { toast(`Not forgotten. ${err.message}`); }
}

async function markUnique() {
  const tags = [...st.checked].filter((t) => !inReport(st.rows.get(t)));
  if (!tags.length) return;
  try {
    await api(`/api/jobs/${JOB}/unique`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags }) });
    await loadRows();
    changed?.postMessage("review");
    st.tags = st.tags.filter((t) => !tags.includes(t));
    tags.forEach((t) => st.checked.delete(t));
    toast(`${plural(tags.length, "tag")} marked as unique supports: not counted, now and in later checks.`, "info");
    renderTitle();
    renderCards();
  } catch (err) { toast(`Not marked. ${err.message}`); }
}

function renderTitle() {
  const left = st.tags.filter((t) => !inReport(st.rows.get(t))).length;
  $("rp-title").textContent = `Type ${st.group.type ?? "?"}: ${left ? plural(left, "tag") + " to check" : "all done"}`;
}

/* ---------- check and confirm ---------- */

// "All tags" and, once "Confirm all" was used, "Fixed by auto confirm": those tags only
function renderTabs() {
  const auto = st.tags.filter(autoConfirmed).length;
  if (!auto) st.view = "all";
  const tabs = $("rv-tabs");
  tabs.hidden = !auto;
  tabs.innerHTML = [["all", `All tags <small>${st.tags.length}</small>`], ["auto", `Fixed by auto confirm <small>${auto}</small>`]]
    .map(([v, label]) => `<button type="button" role="tab" data-view="${v}" aria-selected="${st.view === v}">${label}</button>`).join("");
}

let thumbs;
function renderCards() {
  thumbs?.disconnect();
  renderTabs();
  const shown = st.view === "auto" ? st.tags.filter(autoConfirmed) : st.tags;
  $("cards").innerHTML = shown.map((tag) => {
    const r = st.rows.get(tag) || { dims: {}, exact: {} };
    const done = inReport(r);
    const auto = autoConfirmed(tag);
    const has = hasDims(tag);
    const on = st.checked.has(tag) && !done;
    const vals = st.letters.map((l) => `<span${r.exact?.[l] != null ? ` title="Exact ${esc(r.exact[l])} mm"` : ""}><b>${esc(l)}</b>${esc(r.dims?.[l] ?? "–")}</span>`).join("");
    const tickable = has || st.group.kind === "notype";   // a no-type tag can be ticked to mark it unique
    return `<div class="rv-card${on ? " on" : ""}${done ? " done" : ""}${auto ? " auto" : ""}">
      <div class="rv-card-head"><label class="rv-check"><input type="checkbox" ${on ? "checked" : ""} ${done || !tickable ? "disabled" : ""} data-tag="${esc(tag)}">
        <span>${esc(tag)}</span></label>${auto ? '<span class="rv-auto" title="Confirmed with Confirm all, not looked at one by one">Auto confirmed</span>' : ""}</div>
      <div class="modelspace rv-thumb" data-tag="${esc(tag)}"><span class="msg">…</span></div>
      <div class="rv-vals">${vals}</div>
      <div class="rv-card-foot">${auto ? `<button type="button" class="link rv-fix" data-tag="${esc(tag)}">Review it</button>`
        : done ? '<span class="rv-done">In the report</span>'
        : `<button type="button" class="link rv-fix" data-tag="${esc(tag)}">${has ? "Mark the sides" : "Measure it"}</button>`}
        <button type="button" class="link rv-cad" data-tag="${esc(tag)}">Open in CAD</button></div>
    </div>`;
  }).join("");
  thumbs = new IntersectionObserver((entries) => entries.forEach(async (en) => {
    if (!en.isIntersecting) return;
    thumbs.unobserve(en.target);
    try { en.target.innerHTML = await api(`/api/jobs/${JOB}/drawing/${encodeURIComponent(en.target.dataset.tag)}.svg`); }
    catch { en.target.innerHTML = '<span class="msg">No drawing</span>'; }
  }), { rootMargin: "400px" });
  document.querySelectorAll("#cards .rv-thumb").forEach((el) => thumbs.observe(el));
  renderCount();
}

function renderCount() {
  const ticked = [...st.checked].filter((t) => !inReport(st.rows.get(t)));
  const n = ticked.filter(hasDims).length;
  $("count").textContent = `${ticked.length} of ${plural(st.tags.length, "tag")} ticked`;
  $("confirm").textContent = n ? `Confirm ${plural(n, "tag")} into the report` : "Confirm into the report";
  $("confirm").disabled = !n;
  $("unique").textContent = ticked.length ? `Mark ${plural(ticked.length, "tag")} as unique` : "Mark as unique";
  $("unique").disabled = !ticked.length;
}

async function confirmChecked() {
  const g = st.group;
  const tags = [...st.checked].filter((t) => !inReport(st.rows.get(t)));
  if (!tags.length) return;
  $("confirm").disabled = true;
  try {
    const accept = g.kind === "lookalike" && g.other ? { type: g.type, other: Number(g.other) } : null;
    const { confirmed } = await api(`/api/jobs/${JOB}/confirm`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tags, accept }) });
    await loadRows();
    changed?.postMessage("review");
    toast(`${plural(confirmed.length, "tag")} added to the report.` +
      (accept ? ` Next time, Type ${g.type} drawings that also fit Type ${g.other} are taken as Type ${g.type}.` : ""), "info");
    renderTitle();
    renderCards();
  } catch (err) {
    toast(`Not confirmed. ${err.message}`);
    renderCount();
  }
}

/* ---------- fix the sides ---------- */
// The drawing measured with its views lined up with the sheet's: as the tool did, or as the engineer sets them
// (which drawing view is which sheet view, flipped or turned), or as the tool works out from a side clicked for
// a letter. A drawing no type fits falls back to picking every length by hand (st.fix stays null).

const VIEW_WORD = { top: "Top view", front: "Front view", side: "Side view" };
const VIEW_NAME = { top: "Top", front: "Front", side: "Side" };
const offerById = (id) => st.offers.find((o) => o.id === id);
const letterOf = (id) => Object.keys(st.assign).find((l) => st.assign[l] === id);
const sameSide = (o, v) => v && o.view === v.view && o.axis === v.axis && Math.abs(o.c1 - v.c1) < 1e-6 && Math.abs(o.c2 - v.c2) < 1e-6;
const fixValue = (l) => (st.manual[l] != null ? offerById(st.manual[l])?.value : st.fix?.values[l]?.value);

async function fixMode(tag) {
  setTab(true);
  tag = tag || st.tag || st.tags.find((t) => !inReport(st.rows.get(t))) || st.tags[0];
  st.tag = tag;
  st.fix = null;
  st.wanted = {};
  st.manual = {};
  renderTagbar(tag);
  $("pick-dwg").innerHTML = '<span class="msg">Drawing…</span>';
  $("offers").innerHTML = "";
  $("lineup").innerHTML = "";
  $("fit").textContent = "";
  try {
    const fix = await api(`/api/jobs/${JOB}/sides/${encodeURIComponent(tag)}?type=${st.group.type ?? ""}`);
    if (st.tag !== tag) return;
    showFix(fix);
  } catch {
    if (st.tag === tag) pickMode(tag);   // no type to line it up with: every length by hand
  }
}

function renderTagbar(tag) {
  $("tag-select").innerHTML = st.tags.map((t) => `<option value="${esc(t)}"${t === tag ? " selected" : ""}>${esc(t)}${inReport(st.rows.get(t)) ? "  (in the report)" : ""}</option>`).join("");
  const i = st.tags.indexOf(tag);
  $("tag-prev").disabled = i <= 0;
  $("tag-next").disabled = i >= st.tags.length - 1;
}

function showFix(fix) {
  st.fix = fix;
  st.offers = fix.offers;
  $("pick-dwg").innerHTML = fix.svg;
  $("pick-dwg").reset?.();
  $("pick-dwg-cap").innerHTML = `<strong>${esc(st.tag)}</strong>: its lengths as the sheet's arrows give them`;
  st.active = st.active && st.letters.includes(st.active) ? st.active : st.letters[0];
  renderFix();
}

async function tryFix(body) {
  try {
    const fix = await api(`/api/jobs/${JOB}/sides/${encodeURIComponent(st.tag)}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: st.group.type, views: st.fix.views, ...body }) });
    return fix;
  } catch (err) {
    toast(`Not measured. ${err.message}`);
    return null;
  }
}

// The lengths the drawing offers, one row per view and direction: a fixed label column and the lengths, shortest
// first, wrapping in their own column. Lengths of the same value in a row are one choice (a channel's two faces
// give the same span twice); the one a letter sits on is kept.
function lengthsHtml(letterAt) {
  const rows = new Map();
  for (const o of st.offers) {
    const key = `${o.view}|${o.axis}`;
    if (!rows.has(key)) rows.set(key, new Map());
    const byValue = rows.get(key);
    const v = o.value.toFixed(1);
    if (!byValue.has(v) || (letterAt(o) && !letterAt(byValue.get(v)))) byValue.set(v, o);
  }
  const order = ["top", "front", "side"];
  const keys = [...rows.keys()].sort((a, b) => order.indexOf(a.split("|")[0]) - order.indexOf(b.split("|")[0]) || a.localeCompare(b));
  if (!keys.length) return '<p class="rv-hint">This drawing offers no lengths to pick.</p>';
  let lastView = "";
  return keys.map((key) => {
    const [view, axis] = key.split("|");
    const first = view !== lastView;
    lastView = view;
    const chips = [...rows.get(key).values()].sort((a, b) => a.value - b.value).map((o) => {
      const l = letterAt(o);
      return `<button type="button" class="rv-len${l ? " taken" : ""}" data-id="${o.id}" title="Exact ${esc(o.value)} mm"${l ? ` aria-label="${esc(l)}: ${esc(o.value)} mm"` : ""}>` +
        `${l ? `<b>${esc(l)}</b>` : ""}<span>${esc(o.value.toFixed(1))}</span></button>`;
    }).join("");
    return `<div class="rv-len-row${first ? " starts" : ""}">
      <span class="rv-len-view">${first ? VIEW_WORD[view] || view : ""}</span>
      <span class="rv-len-dir">${axis === "x" ? "Across" : "Up and down"}</span>
      <div class="rv-len-chips">${chips}</div></div>`;
  }).join("");
}

function renderFix() {
  const fix = st.fix;
  const manual = Object.keys(st.manual);
  const missing = st.letters.filter((l) => fixValue(l) == null);
  const fit = $("fit");
  fit.className = `rp-fit ${fix.fits && !manual.length ? "ok" : missing.length ? "bad" : "warn"}`;
  const [head, detail] = fix.fits && !manual.length
    ? [`✓ Fits Type ${st.group.type}: every letter measured as the sheet shows it`, `Lined up with ${fix.described}`]
    : missing.length ? [`✗ ${missing.join(", ")} not measured`, fix.why.join("; ")]
      : [`${manual.join(", ")} set by hand; the other letters as the sheet shows them`, `Lined up with ${fix.described}`];
  fit.innerHTML = `<strong>${esc(head)}</strong>${detail ? `<span>${esc(detail)}</span>` : ""}`;
  $("lineup-panel").hidden = false;
  // one row per drawing view: which sheet view it is, and which way it lies
  const toggle = (on, act, label, icon) =>
    `<button type="button" class="rp-flip" data-act="${act}" aria-pressed="${on}" aria-label="${label}" title="${label}">${icon}</button>`;
  $("lineup").innerHTML = `<div class="rp-lineup-head" aria-hidden="true"><span>Drawing view</span><span>Is the sheet's</span>
      <span>Mirror</span><span>Flip</span><span>Turn 90°</span></div>` +
    Object.entries(fix.views).map(([sheet, v]) => `<div class="rp-lineup-row" data-sheet="${sheet}">
      <b>${VIEW_NAME[v.dwg]}</b>
      <select data-act="view" aria-label="Which of the sheet's views the drawing's ${v.dwg} view is">${fix.sheet_views.map((s) =>
        `<option value="${s}"${s === sheet ? " selected" : ""}>${VIEW_NAME[s]} view</option>`).join("")}</select>
      ${toggle(v.sx < 0, "sx", `Mirror the ${v.dwg} view left to right`, "↔")}
      ${toggle(v.sy < 0, "sy", `Flip the ${v.dwg} view upside down`, "↕")}
      ${toggle(v.swap, "swap", `Turn the ${v.dwg} view 90°`, "⟳")}
    </div>`).join("");
  $("letters").innerHTML = st.letters.map((l) => {
    const value = fixValue(l);
    return `<button type="button" role="radio" class="rv-letter${st.manual[l] != null ? " manual" : ""}" data-l="${esc(l)}" aria-checked="${l === st.active}">
      <b>${esc(l)}</b><small>${value != null ? `${esc(value.toFixed(1))} mm` : "not measured"}</small></button>`;
  }).join("");
  $("hint").textContent = `Wrong length for ${st.active}? Click the right one below and the tool turns the views so the ` +
    `sheet's arrows give it, then measures the other letters to match. Keys A–Z choose the letter.`;
  const letterAt = (o) => st.letters.find((l) => (st.manual[l] != null ? st.manual[l] === o.id : sameSide(o, fix.values[l])));
  $("offers").innerHTML = lengthsHtml(letterAt);
  paintHover();
  $("pick-count").textContent = missing.length ? `${missing.length} of ${plural(st.letters.length, "letter")} not measured`
    : `All ${plural(st.letters.length, "letter")} measured`;
  $("apply").disabled = missing.length > 0;
  $("apply").textContent = "Confirm and next";
  const others = st.tags.filter((t) => t !== st.tag && !inReport(st.rows.get(t))).length;
  $("apply-all").hidden = !others;
  $("apply-all").disabled = !(fix.fits && !manual.length);
  $("apply-all").textContent = `Apply to all ${others + 1} tags like this`;
}

async function fixLineUp(sheet, act, value) {
  const views = structuredClone(st.fix.views);
  if (act === "view") {
    const other = Object.keys(views).find((s) => s === value);   // the sheet view it takes: the two swap drawings
    if (other && other !== sheet) [views[sheet], views[other]] = [views[other], views[sheet]];
    else if (!other) { views[value] = views[sheet]; delete views[sheet]; }
  } else if (act === "swap") views[sheet].swap = !views[sheet].swap;
  else views[sheet][act] = -views[sheet][act];
  st.wanted = {};
  const fix = await tryFix({ views, wanted: {} });
  if (fix) showFix(fix);
}

async function placeLetter(id) {
  const l = st.active;
  const wanted = { ...st.wanted, [l]: id };
  delete st.manual[l];
  const fix = await tryFix({ wanted });
  if (!fix) return;
  if (fix.solved) {
    st.wanted = wanted;
    showFix(fix);
    toast(`${l} is that side when ${fix.described}. The other letters follow the sheet.`, "info");
  } else {
    st.manual[l] = id;   // no line-up gives it: this letter is set by hand
    st.active = st.letters.find((x) => fixValue(x) == null) || l;
    renderFix();
    toast(`No way of lining up the views gives ${l} there, so ${l} is set by hand.`, "info");
  }
}

// The confirmed lengths: by the line-up when nothing is set by hand, otherwise by the edges of every letter.
async function useFix(all) {
  const g = st.group;
  const tag = st.tag;
  if (Object.keys(st.manual).length) {
    const picks = {};
    for (const l of st.letters) {
      const o = st.manual[l] != null ? offerById(st.manual[l]) : st.offers.find((x) => sameSide(x, st.fix.values[l]));
      if (!o) { toast(`${l} can't be confirmed: pick its length below first.`); return null; }
      picks[l] = o.picks;
    }
    await api(`/api/jobs/${JOB}/teach`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag, type: g.type, picks }) });
    return [tag];
  }
  const tags = all ? st.tags.filter((t) => !inReport(st.rows.get(t))) : [];
  const res = await api(`/api/jobs/${JOB}/sides/${encodeURIComponent(tag)}/use`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ type: g.type, views: st.fix.views, tags }) });
  if (all && res.skipped.length) toast(`${plural(res.measured.length, "tag")} measured this way; ${plural(res.skipped.length, "tag")} ` +
    "don't line up the same way and stay as they were.", "info");
  return res.measured;
}

async function confirmAndNext() {
  $("apply").disabled = true;
  try {
    const tags = await useFix(false);
    if (!tags) { renderFix(); return; }
    await api(`/api/jobs/${JOB}/confirm`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags: [st.tag] }) });
    await loadRows();
    changed?.postMessage("review");
    renderTitle();
    const next = st.tags.find((t) => !inReport(st.rows.get(t)));
    toast(`${st.tag} is in the report.${next ? "" : " Every tag in this group is done."}`, "info");
    if (next) fixMode(next); else { setTab(false); renderCards(); }
  } catch (err) {
    toast(`Not confirmed. ${err.message}`);
    renderFix();
  }
}

async function applyAll() {
  $("apply-all").disabled = true;
  try {
    const measured = await useFix(true);
    if (!measured) return;
    await loadRows();
    changed?.postMessage("review");
    measured.forEach((t) => st.checked.add(t));
    setTab(false);
    renderCards();
    toast(`${plural(measured.length, "tag")} measured this way. Look them over, then confirm.`, "info");
  } catch (err) {
    toast(`Not applied. ${err.message}`);
    renderFix();
  }
}

/* ---------- pick every length by hand (a drawing no type fits) ---------- */

// "check": the group's cards; "mark": mark the sides on one drawing (mark.js); "pick": line the views up by hand
// (reached from the mark screen's Advanced)
function setMode(mode) {
  $("tab-check").setAttribute("aria-selected", String(mode === "check"));
  $("tab-pick").setAttribute("aria-selected", String(mode !== "check"));
  for (const m of ["check", "pick", "mark"]) {
    $(`mode-${m}`).hidden = mode !== m;
    $(`foot-${m}`).hidden = mode !== m;
  }
  document.body.classList.toggle("marking", mode === "mark");
}

function setTab(pick) { setMode(pick ? "pick" : "check"); }

async function pickMode(tag) {
  setTab(true);
  tag = tag || st.tag || st.tags.find((t) => !inReport(st.rows.get(t))) || st.tags[0];
  st.tag = tag;
  st.fix = null;
  renderTagbar(tag);
  $("lineup").innerHTML = "";
  $("fit").textContent = "";
  $("pick-dwg-cap").innerHTML = `<strong>${esc(tag)}</strong>: point at a length below to see it here`;
  $("pick-dwg").innerHTML = '<span class="msg">Drawing…</span>';
  $("offers").innerHTML = "";
  st.offers = [];
  st.assign = {};
  const q = `type=${st.group.type ?? ""}&tracks=${st.letters.length + 1}`;
  try {
    const [list, svg] = await Promise.all([
      api(`/api/jobs/${JOB}/offer-list/${encodeURIComponent(tag)}?type=${st.group.type ?? ""}`),
      api(`/api/jobs/${JOB}/offers/${encodeURIComponent(tag)}.svg?${q}`)]);
    if (st.tag !== tag) return;
    st.offers = list.offers;
    st.assign = { ...list.taken };
    $("pick-dwg").innerHTML = svg;
    $("pick-dwg").reset?.();
  } catch (err) {
    $("pick-dwg").innerHTML = `<span class="msg">${esc(err.message)}</span>`;
  }
  st.active = st.letters.find((l) => st.assign[l] == null) || st.letters[0];
  renderPick();
}

function renderPick() {
  $("letters").innerHTML = st.letters.map((l) => {
    const o = offerById(st.assign[l]);
    return `<button type="button" role="radio" class="rv-letter" data-l="${esc(l)}" aria-checked="${l === st.active}">
      <b>${esc(l)}</b><small>${o ? `${esc(+o.value.toFixed(1))} mm` : "not picked"}</small></button>`;
  }).join("");
  $("hint").textContent = `Picking ${st.active}: point at a length to see it on the drawing, click it to take it. Keys A–Z choose the letter.`;
  $("lineup-panel").hidden = true;
  $("offers").innerHTML = lengthsHtml((o) => letterOf(o.id));
  paintOffers();
  const picked = st.letters.filter((l) => st.assign[l] != null).length;
  $("pick-count").textContent = `${picked} of ${plural(st.letters.length, "letter")} picked`;
  $("apply").disabled = picked < st.letters.length;
  $("apply").textContent = st.group.kind === "notype" ? "Use these lengths for this tag" : `Measure all Type ${st.group.type} tags this way`;
  $("apply-all").hidden = true;
}

// Fix mode: the server draws the letters measured by the sheet's arrows. A letter set by hand is drawn on the length
// picked for it instead (its own line hidden), and the length pointed at is shown on top.
function paintHover() {
  const byHand = new Map(Object.entries(st.manual).map(([l, id]) => [id, l]));
  document.querySelectorAll("#pick-dwg g.measure[data-letter]").forEach((el) => {
    el.classList.toggle("replaced", st.manual[el.dataset.letter] != null);
  });
  document.querySelectorAll("#pick-dwg g.offer").forEach((el) => {
    const id = Number(el.dataset.id);
    const l = byHand.get(id);
    el.classList.toggle("taken", l != null);
    el.classList.toggle("hover", id === st.hover && l == null);
    const label = el.querySelector("text");
    if (label) {
      label.dataset.value ??= label.textContent;
      label.textContent = l ? `${l} ${label.dataset.value}` : label.dataset.value;
    }
  });
}

const paint = () => (st.fix ? paintHover() : paintOffers());

// The picked lengths stacked one track apart per view and direction (shortest nearest the drawing), and the one
// pointed at outside them, so no two dimensions lie on top of each other.
function paintOffers() {
  const step = Number(document.querySelector("#pick-dwg svg")?.dataset.step || 0);
  const lanes = new Map();
  st.letters.map((l) => offerById(st.assign[l])).filter(Boolean).sort((a, b) => a.value - b.value).forEach((o) => {
    const key = `${o.view}|${o.axis}`;
    const n = lanes.get(key) || 0;
    lanes.set(key, n + 1);
    o.lane = n;
  });
  document.querySelectorAll("#pick-dwg g.offer").forEach((el) => {
    const o = offerById(Number(el.dataset.id));
    if (!o) return;
    const l = letterOf(o.id);
    const pointed = o.id === st.hover && l == null;
    el.classList.toggle("taken", l != null);
    el.classList.toggle("hover", pointed);
    const lane = l != null ? o.lane : pointed ? lanes.get(`${o.view}|${o.axis}`) || 0 : 0;
    if (lane) el.setAttribute("transform", o.axis === "x" ? `translate(0 ${-step * lane})` : `translate(${step * lane} 0)`);
    else el.removeAttribute("transform");
    const label = el.querySelector("text");
    if (label) {
      label.dataset.value ??= label.textContent;
      label.textContent = l ? `${l} ${label.dataset.value}` : label.dataset.value;
    }
  });
}

function pickOffer(id) {
  const prev = letterOf(id);
  if (prev) delete st.assign[prev];
  st.assign[st.active] = id;
  st.active = st.letters.find((l) => st.assign[l] == null) || st.active;
  renderPick();
}

async function applyPicks() {
  const g = st.group;
  const picks = Object.fromEntries(st.letters.map((l) => [l, offerById(st.assign[l]).picks]));
  $("apply").disabled = true;
  try {
    const res = await api(`/api/jobs/${JOB}/teach`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tag: st.tag, type: g.type, picks }) });
    await loadRows();
    changed?.postMessage("review");
    if (res.mode === "rule") {
      toast(`Type ${g.type}: ${res.letters.join(", ")} now measured the way you picked, on ${plural(res.measured_again.length, "tag")}. ` +
        "Check them here and confirm. The tool keeps this for next time.", "info");
      st.tags.forEach((t) => { if (hasDims(t)) st.checked.add(t); });
    } else {
      toast(`${st.tag} measured with the lengths you picked. Confirm it to add it to the report.`, "info");
      st.checked.add(st.tag);
    }
    setTab(false);
    renderCards();
  } catch (err) {
    toast(`Not applied. ${err.message}`);
    $("apply").disabled = false;
  }
}

async function openInCad(tag) {
  try {
    const { opened } = await api(`/api/jobs/${JOB}/open/${encodeURIComponent(tag)}`, { method: "POST" });
    toast(`Opening ${opened}. It's a read-only copy.`, "info");
  } catch (err) {
    toast(`The drawing didn't open. ${err.message}`);
  }
}

/* ---------- wiring ---------- */

$("tab-check").addEventListener("click", () => { setTab(false); renderCards(); });
$("tab-pick").addEventListener("click", () => markMode());
$("cards").addEventListener("change", (e) => {
  const t = e.target.dataset.tag;
  if (!t) return;
  if (e.target.checked) st.checked.add(t); else st.checked.delete(t);
  e.target.closest(".rv-card").classList.toggle("on", e.target.checked);
  renderCount();
});
$("rv-tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-view]");
  if (b && b.dataset.view !== st.view) { st.view = b.dataset.view; renderCards(); }
});
$("cards").addEventListener("click", (e) => {
  const fix = e.target.closest(".rv-fix");
  if (fix) markMode(fix.dataset.tag);
  // an auto-confirmed card opens from its drawing too
  const thumb = e.target.closest(".rv-card.auto .rv-thumb");
  if (thumb) markMode(thumb.dataset.tag);
  const cad = e.target.closest(".rv-cad");
  if (cad) openInCad(cad.dataset.tag);
});
const renderLetters = () => (st.fix ? renderFix() : renderPick());
$("confirm").addEventListener("click", confirmChecked);
$("unique").addEventListener("click", markUnique);
$("forget").addEventListener("click", forgetTaught);
$("apply").addEventListener("click", () => (st.fix ? confirmAndNext() : applyPicks()));
$("apply-all").addEventListener("click", applyAll);
$("back-mark").addEventListener("click", () => markMode(st.tag));
$("clear").addEventListener("click", () => {
  if (st.fix) fixMode(st.tag);
  else { delete st.assign[st.active]; renderPick(); }
});
$("tag-select").addEventListener("change", (e) => fixMode(e.target.value));
$("tag-prev").addEventListener("click", () => fixMode(st.tags[st.tags.indexOf(st.tag) - 1]));
$("tag-next").addEventListener("click", () => fixMode(st.tags[st.tags.indexOf(st.tag) + 1]));
$("tag-cad").addEventListener("click", () => st.tag && openInCad(st.tag));
$("lineup").addEventListener("change", (e) => {
  const row = e.target.closest(".rp-lineup-row");
  if (row && e.target.dataset.act === "view") fixLineUp(row.dataset.sheet, "view", e.target.value);
});
$("lineup").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-act]");
  if (b) fixLineUp(b.closest(".rp-lineup-row").dataset.sheet, b.dataset.act);
});
$("letters").addEventListener("click", (e) => {
  const b = e.target.closest(".rv-letter");
  if (b) { st.active = b.dataset.l; renderLetters(); }
});
$("offers").addEventListener("click", (e) => {
  const b = e.target.closest(".rv-len");
  if (b) (st.fix ? placeLetter : pickOffer)(Number(b.dataset.id));
});
$("offers").addEventListener("pointerover", (e) => {
  const b = e.target.closest(".rv-len");
  st.hover = b ? Number(b.dataset.id) : null;
  paint();
});
$("offers").addEventListener("pointerleave", () => { st.hover = null; paint(); });
$("offers").addEventListener("focusin", (e) => {
  const b = e.target.closest(".rv-len");
  if (b) { st.hover = Number(b.dataset.id); paint(); }
});
document.addEventListener("keydown", (e) => {
  if (!$("mode-mark").hidden) return;   // the mark screen has its own keys (mark.js)
  if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName) && e.target.type !== "checkbox") return;
  const picking = !$("mode-pick").hidden;
  if (picking && e.key === "Escape") { markMode(st.tag); return; }
  if (picking && /^[a-z]$/i.test(e.key) && st.letters.includes(e.key.toUpperCase())) {
    st.active = e.key.toUpperCase();
    renderLetters();
  } else if (e.key === "Enter" && !e.target.closest("button")) {
    e.preventDefault();
    (picking ? $("apply") : $("confirm")).click();
  }
});
$("rp-back").addEventListener("click", (e) => {
  // the results are usually still open in the tab this page came from
  if (window.opener && !window.opener.closed) { e.preventDefault(); window.opener.focus(); window.close(); }
});

init();
