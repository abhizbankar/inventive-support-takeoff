"use strict";

// Mark the sides: the type sheet and the drawing side by side. Click two points on the drawing, type which side it
// is, Enter. Pointing at a letter lights it up on the sheet. Enter with nothing open confirms the tag and opens the
// next one. Uses review.js's st, api, toast, $, esc, JOB, loadRows, changed, inReport, renderTitle, renderCards,
// openInCad, setMode and fixMode.

const NS = "http://www.w3.org/2000/svg";
const SNAP_PX = 14;          // how near a point the pointer must be, on screen
const mk = { tag: null, data: null, type: null, sheetKey: "", marks: null,
             first: null, second: null, hover: null, axis: null, pinned: false,
             set: {}, peek: null, vb: null, busy: false,
             streak: 0, restArmed: null };   // tags confirmed as the tool measured them, in a row; "Confirm the rest" asked once

// Tags confirmed as the tool measured them, in a row, before the rest of the group can be confirmed at once.
const TRUST_AFTER = 5;

function svgEl(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
const mm = (units) => units * mk.data.drawing.scale;
const fmt = (v) => (Math.round(v * 10) / 10).toFixed(1);

/* ---------- opening a tag ---------- */

async function markMode(tag) {
  setMode("mark");
  tag = tag || st.tag || st.tags.find((t) => !inReport(st.rows.get(t))) || st.tags[0];
  if (!tag) return;
  st.tag = tag;
  mk.tag = tag;
  // nothing of the last tag may be confirmed or marked on while this one loads
  Object.assign(mk, { data: null, set: {}, first: null, second: null, hover: null, pinned: false, peek: null });
  document.activeElement?.blur();   // a button clicked last must not take the next Enter
  if (mk.type == null && st.group.kind === "mismatch" && st.group.other) mk.type = Number(st.group.other);
  fitPanes();
  renderBar();
  $("mk-ask").textContent = "Loading the drawing…";
  $("mk-dwg").innerHTML = "";
  hideWhich();
  try {
    const q = mk.type != null ? `?type=${mk.type}` : "";
    const data = await api(`/api/jobs/${JOB}/mark/${encodeURIComponent(tag)}${q}`);
    if (mk.tag !== tag) return;
    layoutViews(data);
    Object.assign(mk, { data, set: {}, first: null, second: null, hover: null, pinned: false, peek: null, vb: null });
    fitDrawing();
    drawDrawing();
    renderChips();
    renderBar();   // the type it's shown as, and the choices
    ask();
    loadSheet();
  } catch (err) {
    if (mk.tag !== tag) return;
    mk.data = null;
    $("mk-ask").textContent = err.message;
    $("mk-letters").innerHTML = "";
  }
}

// The drawing's views lie far apart in model space: shown side by side, bottoms level, as the preview does. Only
// where they are drawn moves; lengths are differences within one view, and the server knows points by id.
function layoutViews(d) {
  const views = d.drawing.views, names = Object.keys(views);
  if (!names.length) return;
  const tallest = Math.max(...names.map((n) => views[n].frame[3] - views[n].frame[1]));
  const shift = {};
  let x = 0;
  for (const n of names) {
    const f = views[n].frame;
    shift[n] = [x - f[0], -f[1]];
    x += f[2] - f[0] + 0.25 * tallest;
  }
  for (const n of names) {
    const v = views[n], [dx, dy] = shift[n];
    v.frame = [v.frame[0] + dx, v.frame[1] + dy, v.frame[2] + dx, v.frame[3] + dy];
    v.paths.forEach((p) => { p.pts = p.pts.map((q) => [q[0] + dx, q[1] + dy]); });
  }
  d.drawing.points.forEach((p) => { const s = shift[p.view]; if (s) { p.x += s[0]; p.y += s[1]; } });
  d.letters.forEach((l) => {
    const s = l.line && shift[l.line.view];
    if (s) { const k = l.line.axis === "x" ? 0 : 1; l.line = { ...l.line, c1: l.line.c1 + s[k], c2: l.line.c2 + s[k] }; }
  });
}

function renderBar() {
  const i = st.tags.indexOf(mk.tag);
  $("mk-tag").textContent = mk.tag;
  const type = mk.data?.type ?? st.group.type, listed = st.rows.get(mk.tag)?.client_type;
  $("mk-count").textContent = `Tag ${i + 1} of ${st.tags.length}, Type ${type ?? "unknown"}`
    + (typeof listed === "number" && type != null && listed !== type ? ` (listed as ${listed})` : "")
    + (autoConfirmed(mk.tag) ? " · auto confirmed: check it and press Enter" : "");
  $("mk-prev").disabled = i <= 0;
  $("mk-next").disabled = i >= st.tags.length - 1;
  renderRest();
  renderTypes();
}

// The types the tag is said to be, side by side: choosing one shows that type's sheet, measures the drawing as it,
// and Confirm puts the tag in the report as that type.
function renderTypes() {
  const box = $("mk-types"), d = mk.data;
  const choices = (d?.choices || []).slice();
  if (d?.type != null && !choices.some((c) => c.type === d.type)) choices.unshift({ type: d.type, why: "chosen" });
  box.hidden = choices.length < 2;
  if (box.hidden) return;
  box.innerHTML = `<span class="mk-typebar-l">Which type?</span>` + choices.map((c) =>
    `<button type="button" role="radio" aria-checked="${c.type === d.type}" data-type="${esc(c.type)}">`
    + `<strong>Type ${esc(c.type)}</strong><small>${esc(c.why)}</small></button>`).join("");
}

// the two panes take the height left between the bar and the footer
function fitPanes() {
  const panes = document.querySelector(".mk-panes");
  const foot = $("foot-mark").closest(".rp-foot");
  const top = panes.getBoundingClientRect().top;
  panes.style.height = `${Math.max(420, window.innerHeight - top - foot.offsetHeight - 14)}px`;
}

/* ---------- the type sheet, with each letter's dimension ready to light up ---------- */

async function loadSheet() {
  const d = mk.data, box = $("mk-pdf");
  const key = `${d.sheet}|${d.type}`;
  if (key === mk.sheetKey) return;
  mk.sheetKey = key;
  mk.marks = null;
  if (!d.has_type) {
    box.innerHTML = '<span class="msg">This drawing matches no type on the type sheets</span>';
    return;
  }
  box.innerHTML = '<span class="msg">Loading the type sheet…</span>';
  try {
    const marks = await api(`/api/library/${d.sheet}/type_${d.type}/marks`);
    if (mk.sheetKey !== key) return;
    mk.marks = marks;
    const svg = svgEl("svg", { viewBox: `0 0 ${marks.width} ${marks.height}`, role: "img",
      "aria-label": `Type ${d.type} on the type sheet` });
    svgEl("image", { href: `/api/library/${d.sheet}/type_${d.type}/large.png`, width: marks.width, height: marks.height }, svg);
    svgEl("rect", { class: "mk-dim", width: marks.width, height: marks.height }, svg);
    const w = Math.max(marks.width, marks.height) / 250;   // highlight weight, as a share of the picture
    const defs = svgEl("defs", {}, svg);
    const head = svgEl("marker", { id: "mk-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 3, markerHeight: 3,
      orient: "auto-start-reverse" }, defs);
    svgEl("path", { d: "M0 1 L10 5 L0 9 z", fill: "#f2a900" }, head);
    for (const [letter, m] of Object.entries(marks.letters)) {
      const g = svgEl("g", { class: "mk-hl", "data-letter": letter }, svg);
      if (m.line) {
        const [x1, y1, x2, y2] = m.line;
        svgEl("line", { x1, y1, x2, y2, "stroke-width": w, "marker-start": "url(#mk-arrow)", "marker-end": "url(#mk-arrow)" }, g);
      }
      const [lx0, ly0, lx1, ly1] = m.label, pad = w * 1.5;
      svgEl("rect", { x: lx0 - pad, y: ly0 - pad, width: lx1 - lx0 + 2 * pad, height: ly1 - ly0 + 2 * pad,
        rx: pad, "stroke-width": w * 0.6 }, g);
    }
    box.innerHTML = "";
    box.appendChild(svg);
    zoomable(box);
    box.reset();
  } catch (err) {
    if (mk.sheetKey === key) box.innerHTML = `<span class="msg">${esc(err.message)}</span>`;
  }
}

// light one letter up on the sheet (and, while a chip is pointed at, the tool's own length on the drawing)
function light(letter, peek = false) {
  const svg = $("mk-pdf").querySelector("svg");
  if (svg && mk.marks) {
    const dim = svg.querySelector(".mk-dim");
    svg.querySelectorAll(".mk-hl").forEach((g) => g.classList.toggle("on", g.dataset.letter === letter));
    const on = letter && svg.querySelector(`.mk-hl[data-letter="${letter}"]`);
    dim.classList.toggle("on", !!on);
    if (on) {
      svg.appendChild(on);   // drawn above the dimming
      revealOnSheet(letter);
    }
  }
  const before = mk.peek;
  mk.peek = peek ? letter : null;
  if (before !== mk.peek) drawDrawing();
}

function revealOnSheet(letter) {
  const box = $("mk-pdf"), m = mk.marks.letters[letter];
  if (!box.reveal || !m) return;
  const xs = [m.label[0], m.label[2]], ys = [m.label[1], m.label[3]];
  if (m.line) { xs.push(m.line[0], m.line[2]); ys.push(m.line[1], m.line[3]); }
  // picture pixels to the svg's own pixels (it is fitted into the box, centred)
  const bw = box.clientWidth, bh = box.clientHeight;
  const k = Math.min(bw / mk.marks.width, bh / mk.marks.height);
  const ox = (bw - mk.marks.width * k) / 2, oy = (bh - mk.marks.height * k) / 2;
  box.reveal([ox + Math.min(...xs) * k, oy + Math.min(...ys) * k, ox + Math.max(...xs) * k, oy + Math.max(...ys) * k]);
}

/* ---------- the drawing: zoom and pan keep points and text the same size on screen ---------- */

// what is drawn, not the views' frames, which leave wide margins round the support
function bounds() {
  const pts = Object.values(mk.data.drawing.views).flatMap((v) => v.paths.flatMap((p) => p.pts));
  if (!pts.length) return [0, -1, 1, 0];
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), -Math.max(...ys), Math.max(...xs), -Math.min(...ys)];
}

function fitDrawing() {
  const svg = $("mk-dwg"), [x0, y0, x1, y1] = bounds();
  const w = x1 - x0, h = (y1 - y0) * 1.12, r = (svg.clientWidth || 800) / (svg.clientHeight || 500);
  const W = Math.max(w, h * r) * 1.1, H = W / r;
  mk.vb = [(x0 + x1) / 2 - W / 2, (y0 + y1) / 2 - H / 2 + (y1 - y0) * 0.05, W, H];
}

const unit = () => mk.vb[2] / ($("mk-dwg").clientWidth || 800);   // drawing units per screen pixel

function toDrawing(e) {
  const svg = $("mk-dwg"), p = svg.createSVGPoint();
  p.x = e.clientX;
  p.y = e.clientY;
  const q = p.matrixTransform(svg.getScreenCTM().inverse());
  return { x: q.x, y: -q.y };
}

function drawDrawing() {
  const svg = $("mk-dwg");
  svg.innerHTML = "";
  if (!mk.data) return;
  svg.setAttribute("viewBox", mk.vb.join(" "));
  const u = unit();
  for (const v of Object.values(mk.data.drawing.views)) {
    const [fx0, fy0, fx1, fy1] = v.frame;
    svgEl("rect", { class: "mk-frame", x: fx0, y: -fy1, width: fx1 - fx0, height: fy1 - fy0, "stroke-width": u }, svg);
    svgEl("text", { class: "mk-title", x: (fx0 + fx1) / 2, y: -fy0 + 18 * u, "font-size": 13 * u }, svg).textContent = v.title;
    for (const p of v.paths) {
      const d = p.pts.map((q, i) => `${i ? "L" : "M"}${q[0]},${-q[1]}`).join(" ") + (p.closed ? " Z" : "");
      svgEl("path", { class: p.member ? "mk-member" : "mk-part", d, "stroke-width": (p.member ? 2 : 1.2) * u }, svg);
    }
  }
  // the tool's own length for the letter pointed at
  const peek = mk.peek && mk.data.letters.find((l) => l.letter === mk.peek);
  if (peek && peek.line && !mk.set[mk.peek]) toolLength(svg, peek);
  // each side in its own colour; sides along the same edge of a view stand side by side, not on top of each other
  const lanes = {};
  for (const [letter, s] of Object.entries(mk.set).sort(([x], [y]) => x.localeCompare(y))) {
    const [a, b] = s.points.map(pointById);
    const key = `${a.view}|${s.axis}`;
    lanes[key] = (lanes[key] ?? -1) + 1;
    lengthLine(svg, a, b, s.axis, `${letter} ${fmt(s.value)}`, "set", { color: sideColor(letter), lane: lanes[key] });
  }
  const labels = svg.querySelector(".mk-labels");
  if (labels) svg.appendChild(labels);   // above all the sides' lines
  const to = mk.second || (mk.first && mk.hover && validSecond(mk.hover) ? mk.hover : null);
  if (mk.first && to) {
    const axis = axisFor(to);
    const where = lengthLine(svg, mk.first, to, axis, fmt(mm(Math.abs(to[axis] - mk.first[axis]))), "live");
    if (mk.second) placeWhich(where);
  }
  // hollow squares, as AutoCAD marks an endpoint snap; the one under the cursor grows, a picked one fills
  for (const p of mk.data.drawing.points) {
    const sel = p === mk.first || p === mk.second;
    const ok = !mk.second && (mk.first ? validSecond(p) : true);
    const hov = ok && p === mk.hover;
    const half = (sel ? 5.5 : hov ? 7 : ok ? 3.5 : 2.5) * u;
    svgEl("rect", { class: `mk-pt${sel ? " sel" : hov ? " hover" : ok ? "" : " off"}`, x: p.x - half, y: -p.y - half,
      width: 2 * half, height: 2 * half, "stroke-width": (hov || sel ? 2 : 1.3) * u }, svg);
  }
}

const pointById = (id) => mk.data.drawing.points.find((p) => p.id === id);

// One colour per letter, the same on every tag, readable on the dark drawing.
const SIDE_COLORS = ["#5bd18b", "#f2b33d", "#4fb3ff", "#f27bbf", "#a98bff", "#ff8a4c", "#c6e05a", "#3fd6d0"];
const sideColor = (letter) => SIDE_COLORS[(letter.charCodeAt(0) - 65) % SIDE_COLORS.length];

// a dimension between two points along one axis, drawn beside them; returns where its middle is (drawing units).
// `color`: the side's own colour, with its two end points dotted; `lane`: how many lines out from the shape.
function lengthLine(svg, a, b, axis, label, cls, { color = null, lane = 0 } = {}) {
  const u = unit(), off = (26 + lane * 30) * u;
  const g = svgEl("g", { class: `mk-len ${cls}`, ...(color && { style: `--side:${color}` }) }, svg);
  let p1, p2;
  if (axis === "y") {
    const at = Math.max(a.x, b.x) + off;
    p1 = [at, -a.y]; p2 = [at, -b.y];
    svgEl("path", { d: `M${a.x},${-a.y} L${at + 6 * u},${-a.y} M${b.x},${-b.y} L${at + 6 * u},${-b.y}`, "stroke-width": u, opacity: 0.8 }, g);
  } else {
    const at = Math.max(a.y, b.y) + off;
    p1 = [a.x, -at]; p2 = [b.x, -at];
    svgEl("path", { d: `M${a.x},${-a.y} L${a.x},${-at - 6 * u} M${b.x},${-b.y} L${b.x},${-at - 6 * u}`, "stroke-width": u, opacity: 0.8 }, g);
  }
  svgEl("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], "stroke-width": 2.2 * u }, g);
  for (const p of [p1, p2]) svgEl("path", { d: `M${p[0] - 5 * u},${p[1] + 5 * u} L${p[0] + 5 * u},${p[1] - 5 * u}`, "stroke-width": 2.2 * u }, g);
  const cx = (p1[0] + p2[0]) / 2, cy = (p1[1] + p2[1]) / 2;
  const t = svgEl("text", { x: cx, y: cy - 8 * u, "font-size": 16 * u }, g);
  if (axis === "y") t.setAttribute("transform", `rotate(-90 ${cx} ${cy})`);
  t.textContent = label;
  if (color) {
    for (const p of [a, b]) svgEl("circle", { class: "mk-end", cx: p.x, cy: -p.y, r: 4.5 * u }, g);
    // the label on a solid backing, in a layer above every side's line, so no line runs through it
    const layer = svg.querySelector(".mk-labels") || svgEl("g", { class: "mk-len set mk-labels" }, svg);
    const taken = [...layer.querySelectorAll("rect")].map((r) => r.getBoundingClientRect());
    const back = svgEl("rect", { class: "mk-label-back", rx: 3 * u, "stroke-width": 1.2 * u, style: `--side:${color}` }, layer);
    t.setAttribute("style", `--side:${color}`);
    layer.appendChild(t);
    // along its own line: the middle, or the nearest spot where it covers no other side's label
    const place = (f) => {
      const x = p1[0] + (p2[0] - p1[0]) * f, y = p1[1] + (p2[1] - p1[1]) * f, turn = axis === "y" ? `rotate(-90 ${x} ${y})` : "";
      t.setAttribute("x", x); t.setAttribute("y", y - 8 * u); t.setAttribute("transform", turn);
      const box = t.getBBox(), pad = 3 * u;
      Object.entries({ x: box.x - pad, y: box.y - pad, width: box.width + 2 * pad, height: box.height + 2 * pad, transform: turn })
        .forEach(([k, v]) => back.setAttribute(k, v));
      const r = back.getBoundingClientRect();
      return !taken.some((o) => r.left < o.right && o.left < r.right && r.top < o.bottom && o.top < r.bottom);
    };
    [0.5, 0.3, 0.7, 0.18, 0.82].some(place) || place(0.5);
  }
  return [cx, cy];
}

// the tool's length for a letter, between the two edges it measured, beside the view
function toolLength(svg, state) {
  const { view, axis, c1, c2 } = state.line, v = mk.data.drawing.views[view];
  if (!v) return;
  const [fx0, fy0, fx1, fy1] = v.frame;
  const a = axis === "x" ? { x: c1, y: fy1 } : { x: fx1, y: c1 };
  const b = axis === "x" ? { x: c2, y: fy1 } : { x: fx1, y: c2 };
  lengthLine(svg, a, b, axis, `${state.letter} ${fmt(state.value)}`, "peek");
}

/* ---------- marking: two points, then the letter ---------- */

const EPS = 1e-9;
function validSecond(p) {
  const f = mk.first;
  if (!f || p === f || p.view !== f.view) return false;
  if (mk.pinned) return Math.abs(p[mk.axis] - f[mk.axis]) > EPS;
  return Math.abs(p.x - f.x) > EPS || Math.abs(p.y - f.y) > EPS;
}
// across or up and down: the larger difference, unless Tab chose
function axisFor(p) {
  if (mk.pinned) return mk.axis;
  return Math.abs(p.x - mk.first.x) >= Math.abs(p.y - mk.first.y) ? "x" : "y";
}

function nearest(e) {
  const q = toDrawing(e), reach = SNAP_PX * unit();
  let best = null, bd = reach;
  for (const p of mk.data.drawing.points) {
    if (mk.first && !validSecond(p)) continue;
    const d = Math.hypot(p.x - q.x, p.y - q.y);
    if (d < bd) { bd = d; best = p; }
  }
  return best;
}

function clickPoint(p) {
  if (!mk.first) { mk.first = p; mk.pinned = false; }
  else {
    mk.axis = axisFor(p);
    mk.second = p;
    openWhich();
  }
  mk.hover = null;
  drawDrawing();
  ask();
}

function undoPoint() {
  if (mk.second) { mk.second = null; hideWhich(); }
  else if (mk.first) { mk.first = null; mk.pinned = false; }
  drawDrawing();
  ask();
}

function flipAxis() {
  const to = mk.second || mk.hover;
  const shown = mk.second || mk.pinned || !to ? mk.axis : axisFor(to);   // the direction on screen now
  const other = shown === "x" ? "y" : "x";
  if (to && Math.abs(to[other] - mk.first[other]) <= EPS) { toast("No length that way between these two points", "info"); return; }
  mk.axis = other;
  mk.pinned = true;
  if (mk.second) $("mk-len").textContent = fmt(mm(Math.abs(mk.second[other] - mk.first[other])));
  drawDrawing();
}

const letters = () => {
  const own = mk.data.letters.map((l) => l.letter);
  return [...own, ...Object.keys(mk.set).filter((l) => !own.includes(l)).sort()];
};

function nextLetter() {
  const states = Object.fromEntries(mk.data.letters.map((l) => [l.letter, l.status]));
  const open = letters().filter((l) => !mk.set[l]);
  return open.find((l) => states[l] !== "agrees" && states[l] !== "marked") || open[0] || "";
}

function openWhich() {
  const input = $("mk-letter");
  $("mk-len").textContent = fmt(mm(Math.abs(mk.second[mk.axis] - mk.first[mk.axis])));
  input.value = nextLetter();
  $("mk-which").hidden = false;
  light(input.value || null);
  setTimeout(() => { input.focus(); input.select(); }, 0);
}

function hideWhich() { $("mk-which").hidden = true; }

function placeWhich([cx, cy]) {
  const box = $("mk-dwg-box"), which = $("mk-which"), m = $("mk-dwg").getScreenCTM(), r = box.getBoundingClientRect();
  const x = cx * m.a + m.e - r.left, y = cy * m.d + m.f - r.top;
  which.style.left = `${Math.max(8, Math.min(r.width - 250, x + 24))}px`;
  which.style.top = `${Math.max(56, Math.min(r.height - 130, y - 34))}px`;
}

function setLetter() {
  const input = $("mk-letter"), L = input.value.trim().toUpperCase();
  const allowed = mk.data.has_type ? mk.data.letters.map((l) => l.letter) : "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
  if (!allowed.includes(L)) {
    const w = $("mk-which");
    w.classList.remove("shake");
    void w.offsetWidth;
    w.classList.add("shake");
    input.select();
    return;
  }
  mk.set[L] = { points: [mk.first.id, mk.second.id], axis: mk.axis,
                value: mm(Math.abs(mk.second[mk.axis] - mk.first[mk.axis])) };
  mk.first = mk.second = null;
  mk.pinned = false;
  hideWhich();
  light(null);
  drawDrawing();
  renderChips();
  ask();
}

function ask() {
  const el = $("mk-ask");
  if (!mk.data) return;
  if (mk.second) el.innerHTML = "<span>Type the side and press <kbd>Enter</kbd>. <kbd>Tab</kbd> measures the other way, <kbd>Esc</kbd> picks again.</span>";
  else if (mk.first) el.innerHTML = "<span>Pick the second point. <kbd>Tab</kbd> switches between across and up and down.</span>";
  else {
    const doubt = mk.data.letters.filter((l) => !mk.set[l.letter] && (l.status === "check" || l.status === "missing"));
    const names = doubt.map((l) => l.letter);
    const list = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
    el.innerHTML = doubt.length
      ? `<span><b>${list}</b> ${names.length > 1 ? "aren't" : "isn't"} proved by the drawing. Pick two points to mark a side, or press <kbd>Enter</kbd> if the values are right.</span>`
      : "<span>Pick two points to mark a side, or press <kbd>Enter</kbd> to confirm and open the next tag.</span>";
  }
}

/* ---------- letters ---------- */

const STATUS_TEXT = { agrees: "✓ drawing agrees", check: "? check", missing: "— mark it", marked: "✓ marked" };

function renderChips() {
  const box = $("mk-letters");
  const states = Object.fromEntries(mk.data.letters.map((l) => [l.letter, l]));
  box.innerHTML = letters().map((L) => {
    const s = states[L], own = mk.set[L];
    const status = own ? "marked" : s?.status || "missing";
    const value = own ? own.value : s?.value;
    return `<button type="button" class="mk-chip ${status}" data-letter="${esc(L)}"${own ? ` style="--side:${sideColor(L)}"` : ""} title="${own ? "Click to remove this marking" : "Point to see it on the sheet"}">`
      + `<span class="l">${esc(L)}</span><span class="v">${value == null ? "—" : fmt(value)}</span>`
      + `<span class="s">${STATUS_TEXT[status]}</span></button>`;
  }).join("");
}

/* ---------- closing the tag ---------- */

async function confirmTag() {
  if (!mk.data || mk.data.tag !== mk.tag || mk.busy || mk.second) return;
  const missing = mk.data.letters.filter((l) => l.status === "missing" && !mk.set[l.letter]).map((l) => l.letter);
  if (missing.length) { toast(`Mark ${missing.join(", ")} first: the tool has no value for ${missing.length > 1 ? "them" : "it"}`, "info"); return; }
  const marks = Object.fromEntries(Object.entries(mk.set).map(([L, s]) => [L, { points: s.points, axis: s.axis }]));
  const g = st.group;
  const accept = g.kind === "lookalike" && g.other ? { type: g.type, other: g.other } : null;
  mk.busy = true;
  $("mk-confirm").disabled = true;
  try {
    const out = await api(`/api/jobs/${JOB}/mark/${encodeURIComponent(mk.tag)}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: mk.data.type, marks, accept }) });
    // a side corrected means the tool's guess was wrong here: trust starts over
    mk.streak = Object.keys(marks).length ? 0 : mk.streak + 1;
    const listed = st.rows.get(mk.tag)?.client_type;
    await afterClose(`${mk.tag} is in the report` + (mk.data.type != null && listed !== mk.data.type ? ` as Type ${mk.data.type}` : "")
      + (out.taught ? ` · Type ${mk.data.type} taught: ${out.measured_again.length} tags measured again` : ""));
  } catch (err) {
    toast(`Not confirmed. ${err.message}`);
  } finally {
    mk.busy = false;
    $("mk-confirm").disabled = false;
  }
}

// The group's tags still to close: not in the report, not unique.
const stillOpen = () => st.tags.filter((t) => !inReport(st.rows.get(t)) && st.rows.get(t)?.status !== "UNIQUE – SKIPPED");

// "Confirm the rest": locked until TRUST_AFTER tags in a row were confirmed as the tool measured them.
function renderRest() {
  const b = $("mk-rest"), open = stillOpen(), need = Math.max(0, TRUST_AFTER - mk.streak);
  b.hidden = open.length < 2;
  if (b.hidden) return;
  const pips = Array.from({ length: TRUST_AFTER }, (_, i) => `<span class="${i < mk.streak ? "on" : ""}"></span>`).join("");
  b.disabled = need > 0;
  b.classList.toggle("armed", !!mk.restArmed);
  b.innerHTML = need > 0
    ? `<span class="mk-pips" aria-hidden="true">${pips}</span>Confirm all after ${need} more`
    : mk.restArmed ? `Click again to confirm ${open.length} tags` : `Confirm the remaining ${open.length} tags`;
  b.title = need > 0
    ? `Confirm ${need} more tag${need > 1 ? "s" : ""} as the tool measured them, without marking a side, to confirm the rest at once`
    : "Confirms every remaining tag of this type that has a value for every side; the others stay for a look";
}

async function confirmRest() {
  if (mk.busy || mk.streak < TRUST_AFTER) return;
  const open = stillOpen();
  if (!mk.restArmed) {   // a second click confirms, so one stray click can't close a whole group
    mk.restArmed = setTimeout(() => { mk.restArmed = null; renderRest(); }, 5000);
    renderRest();
    return;
  }
  clearTimeout(mk.restArmed);
  mk.restArmed = null;
  const g = st.group;
  const type = mk.data?.type ?? (g.kind === "mismatch" && g.other ? Number(g.other) : g.type);
  const accept = g.kind === "lookalike" && g.other ? { type: g.type, other: g.other } : null;
  mk.busy = true;
  $("mk-rest").disabled = true;
  try {
    const out = await api(`/api/jobs/${JOB}/confirm-rest`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type, tags: open, accept, group: g.id }) });
    await loadRows();
    changed?.postMessage("review");
    renderTitle();
    const left = Object.entries(out.skipped);
    const why = left.slice(0, 3).map(([t, w]) => `${t}: ${w}`).join("; ");
    toast(`${out.confirmed.length} tags confirmed into the report.` +
      (left.length ? ` ${left.length} left for a look (${why}${left.length > 3 ? "; …" : ""}).` : " Every tag in this group is done."), "info");
    if (left.length) markMode(left[0][0]);
    else { st.view = "auto"; setMode("check"); renderCards(); }
  } catch (err) {
    toast(`Not confirmed. ${err.message}`);
  } finally {
    mk.busy = false;
    renderRest();
  }
}

async function markUniqueTag() {
  if (mk.busy || !mk.tag) return;
  mk.busy = true;
  try {
    await api(`/api/jobs/${JOB}/unique`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tags: [mk.tag] }) });
    await afterClose(`${mk.tag} marked as a unique support`);
  } catch (err) {
    toast(`Not marked. ${err.message}`);
  } finally {
    mk.busy = false;
  }
}

async function afterClose(message) {
  const done = mk.tag;
  const reviewing = autoConfirmed(done);   // looking over the auto-confirmed tags: the next one of those
  await loadRows();
  changed?.postMessage("review");
  renderTitle();
  const order = st.tags.slice(st.tags.indexOf(done) + 1).concat(st.tags.slice(0, st.tags.indexOf(done)));
  const next = order.find(reviewing ? autoConfirmed : (t) => !inReport(st.rows.get(t)) && st.rows.get(t)?.status !== "UNIQUE – SKIPPED");
  toast(`${message}.${next ? "" : reviewing ? " Every auto-confirmed tag is checked." : " Every tag in this group is done."}`, "info");
  if (next) markMode(next);
  else { setMode("check"); renderCards(); }
}

function step(d) {
  const t = st.tags[st.tags.indexOf(mk.tag) + d];
  if (t) markMode(t);
}

/* ---------- wiring ---------- */

(function wire() {
  const svg = $("mk-dwg");
  let drag = null;
  svg.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !mk.vb) return;
    drag = { x: e.clientX, y: e.clientY, vb: mk.vb.slice(), moved: false };
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!mk.data) return;
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) > 4) { drag.moved = true; svg.classList.add("panning"); }
      if (drag.moved) {
        const u = drag.vb[2] / svg.clientWidth;
        mk.vb = [drag.vb[0] - dx * u, drag.vb[1] - dy * u, drag.vb[2], drag.vb[3]];
        drawDrawing();
        return;
      }
    }
    if (mk.second) return;
    const h = nearest(e);
    if (h !== mk.hover) { mk.hover = h; drawDrawing(); }
  });
  svg.addEventListener("pointerup", (e) => {
    const was = drag;
    drag = null;
    svg.classList.remove("panning");
    if (!was || was.moved || !mk.data || mk.second) return;
    const p = nearest(e);
    if (p) clickPoint(p);
  });
  svg.addEventListener("wheel", (e) => {
    if (!mk.vb) return;
    e.preventDefault();
    const q = toDrawing(e), k = Math.exp(e.deltaY * 0.0015);
    const [x, y, w, h] = mk.vb, py = -q.y;
    mk.vb = [q.x - (q.x - x) * k, py - (py - y) * k, w * k, h * k];
    drawDrawing();
  }, { passive: false });
  svg.addEventListener("dblclick", () => { if (mk.data) { fitDrawing(); drawDrawing(); } });
  svg.addEventListener("pointerleave", () => { if (mk.hover && !mk.second) { mk.hover = null; drawDrawing(); } });

  const input = $("mk-letter");
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); setLetter(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); undoPoint(); }
    else if (e.key === "Tab") { e.preventDefault(); e.stopPropagation(); flipAxis(); }
    else if (/^[a-z]$/i.test(e.key) && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      input.value = e.key.toUpperCase();
      light(input.value);
    }
  });

  const chips = $("mk-letters");
  chips.addEventListener("pointerover", (e) => {
    const c = e.target.closest(".mk-chip");
    if (c) light(c.dataset.letter, true);
  });
  chips.addEventListener("pointerleave", () => light(null));
  chips.addEventListener("focusin", (e) => { const c = e.target.closest(".mk-chip"); if (c) light(c.dataset.letter, true); });
  chips.addEventListener("click", (e) => {
    const c = e.target.closest(".mk-chip");
    if (c && mk.set[c.dataset.letter]) { delete mk.set[c.dataset.letter]; drawDrawing(); renderChips(); ask(); }
  });
  // a marked side pointed at on the drawing lights up on the sheet too
  svg.addEventListener("pointerover", (e) => {
    const g = e.target.closest(".mk-len.set");
    if (g) light(g.querySelector("text").textContent.split(" ")[0]);
  });
  svg.addEventListener("pointerout", (e) => { if (e.target.closest(".mk-len.set")) light(null); });

  $("mk-confirm").addEventListener("click", confirmTag);
  $("mk-unique").addEventListener("click", markUniqueTag);
  $("mk-rest").addEventListener("click", confirmRest);
  $("mk-cad").addEventListener("click", () => mk.tag && openInCad(mk.tag));
  $("mk-adv").addEventListener("click", () => mk.tag && fixMode(mk.tag));
  $("mk-prev").addEventListener("click", () => step(-1));
  $("mk-next").addEventListener("click", () => step(1));
  $("mk-types").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-type]");
    if (!b || mk.busy || Number(b.dataset.type) === mk.data?.type) return;
    mk.type = Number(b.dataset.type);   // stays chosen for the group's next tags
    mk.streak = 0;                      // trust in the tool's values starts over for another type
    markMode(mk.tag);
  });

  document.addEventListener("keydown", (e) => {
    if ($("mode-mark").hidden || e.target === input) return;
    if (e.key === "Enter") {
      // Enter never presses whatever button has focus here: it sets the side, or confirms the tag
      e.preventDefault();
      if (e.repeat || !mk.data) return;
      if (mk.second) setLetter(); else confirmTag();
      return;
    }
    if (!mk.data || ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (mk.second) {
      // the side's box is open but lost focus (a drag on the sheet, a click elsewhere): its keys still go to it
      if (e.key === "Escape") undoPoint();
      else if (e.key === "Tab") { e.preventDefault(); flipAxis(); }
      else if (/^[a-z]$/i.test(e.key) && !e.ctrlKey && !e.altKey) { input.value = e.key.toUpperCase(); light(input.value); }
      input.focus();
      return;
    }
    if (e.key === "Escape") undoPoint();
    else if (e.key === "Tab" && mk.first && !mk.second) { e.preventDefault(); flipAxis(); }
    else if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "ArrowRight") step(1);
  });
  window.addEventListener("resize", () => {
    if ($("mode-mark").hidden) return;
    fitPanes();
    if (mk.data) { fitDrawing(); drawDrawing(); }
  });
})();
