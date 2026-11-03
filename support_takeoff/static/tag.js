"use strict";

// One tag at a time in a window of its own: the drawing and the type sheet full size, side by side.
// /tag?job=<id>&tag=<tag>; Previous / Next (← →) step through the tags the results page's table shows.
const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const JOB = params.get("job");

const st = { job: null, rows: new Map(), library: { internal: null, external: null }, list: null, tag: params.get("tag") };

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

const sheetOf = (r) => r.sheet || (st.job.support_class === "both" ? "" : st.job.support_class);

// The results page's list, or every tag of the check when it hasn't said.
function tags() {
  const saved = TagView.loadList(JOB);
  return saved?.tags?.length ? saved.tags.filter((t) => st.rows.has(t)) : st.job.rows.map((r) => r.tag);
}

function listName() {
  return TagView.loadList(JOB)?.name || "All tags";
}

async function show(tag) {
  const r = st.rows.get(tag);
  if (!r) return;
  st.tag = tag;
  history.replaceState(null, "", `/tag?job=${encodeURIComponent(JOB)}&tag=${encodeURIComponent(tag)}`);
  document.title = `${tag} – Support Take-off`;
  $("t-tag").textContent = tag;
  const [tone, text] = TagView.verdictText(r, sheetOf(r));
  $("t-verdict").className = `verdict ${tone}`;
  $("t-verdict").textContent = text;
  $("t-dims").innerHTML = TagView.dims(r);

  const figs = TagView.figures(r, { sheet: sheetOf(r), both: st.job.support_class === "both", library: st.library, svgId: "t-svg" });
  $("t-panes").className = `tg-panes${figs.length === 1 ? " is-one" : ""}${figs.length === 3 ? " is-three" : ""}`;
  $("t-panes").innerHTML = figs.join("") ||
    `<p class="tg-empty">${r.has_drawing ? "" : "There's no drawing for this tag in the folder, "}and its type isn't on the type sheet.</p>`;
  $("t-panes").querySelectorAll(".zoom").forEach(zoomable);
  $("t-hint").hidden = !figs.length;

  const how = TagView.how(r);
  $("t-how").hidden = !how;
  $("t-how-body").innerHTML = how;
  $("t-open").hidden = !r.has_drawing;
  renderStep();

  if (r.has_drawing) {
    try {
      const svg = await api(`/api/jobs/${JOB}/drawing/${encodeURIComponent(tag)}.svg`);
      if (st.tag === tag) $("t-svg").innerHTML = svg;
    } catch (err) {
      if (st.tag === tag) $("t-svg").innerHTML = `<span class="msg">${err.message}</span>`;
    }
  }
}

function renderStep() {
  const list = tags();
  const i = list.indexOf(st.tag);
  $("t-prev").disabled = i <= 0;
  $("t-next").disabled = i < 0 || i >= list.length - 1;
  $("t-list").textContent = listName();
  $("t-count").textContent = i < 0 ? "Not in this list" : `${i + 1} of ${list.length}`;
}

function step(delta) {
  const list = tags();
  const next = list[list.indexOf(st.tag) + delta];
  if (next && list.indexOf(st.tag) >= 0) {
    show(next);
    window.scrollTo({ top: 0 });
  }
}

async function openDrawing() {
  try {
    const { opened } = await api(`/api/jobs/${JOB}/open/${encodeURIComponent(st.tag)}`, { method: "POST" });
    toast(`Opening ${opened}. It's a read-only copy; edit the original in its own folder.`, "info");
  } catch (err) {
    toast(`The drawing didn't open. ${err.message}`);
  }
}

async function load() {
  st.job = await api(`/api/jobs/${JOB}`);
  st.rows = new Map(st.job.rows.map((r) => [r.tag, r]));
}

async function init() {
  if (!JOB) { $("t-tag").textContent = "No check given"; return; }
  try {
    await load();
    for (const cls of ["internal", "external"]) st.library[cls] = await api(`/api/library/${cls}`).catch(() => null);
  } catch (err) {
    $("t-tag").textContent = "This check isn't open";
    $("t-verdict").textContent = `${err.message}. Run the check again on the results page, then open the tag from there.`;
    return;
  }
  show(st.rows.has(st.tag) ? st.tag : tags()[0]);

  $("t-prev").addEventListener("click", () => step(-1));
  $("t-next").addEventListener("click", () => step(1));
  $("t-open").addEventListener("click", openDrawing);
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, select, textarea") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
  });
  // The results page changed its filter or search: step through its new list.
  window.addEventListener("storage", (e) => { if (e.key === TagView.listKey(JOB)) renderStep(); });
  // Tags confirmed or re-measured elsewhere: show the new results.
  if ("BroadcastChannel" in window) {
    new BroadcastChannel("support-takeoff").addEventListener("message", async () => {
      try { await load(); show(st.tag); } catch { /* the check is gone; keep what's shown */ }
    });
  }
}

init();
