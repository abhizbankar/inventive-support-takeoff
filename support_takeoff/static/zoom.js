"use strict";

// Zoom and pan for a picture box (class "zoom"): the wheel zooms at the pointer, a drag moves, a double-click fits.
// The box's picture (an <img> or <svg> child) may be replaced at any time; box.reset() fits it again.
// A type sheet's picture can be turned a quarter at a time, mirrored and flipped to lie as the drawing does; that is
// kept per sheet and type, and every box showing that type (on this page and in the app's other windows) follows.
const ROTATE_KEY = "support-takeoff:sheet-turn";
const turnedBoxes = new Set();

function sheetTurns() {
  try { return JSON.parse(localStorage.getItem(ROTATE_KEY) || "{}"); } catch { return {}; }
}

// how a type's picture lies: { rot: 0/90/180/270 clockwise, mx: -1 mirrored left to right, my: -1 flipped upside down }
function sheetTurn(key) {
  const t = sheetTurns()[key];
  return typeof t === "number" ? { rot: t, mx: 1, my: 1 } : { rot: 0, mx: 1, my: 1, ...t };
}

function setSheetTurn(key, turn) {
  const all = sheetTurns();
  if (turn.rot || turn.mx < 0 || turn.my < 0) all[key] = turn; else delete all[key];
  try { localStorage.setItem(ROTATE_KEY, JSON.stringify(all)); } catch { /* storage off: this page only */ }
  turnedBoxes.forEach((b) => { try { b.turned?.(key); } catch (err) { console.error(err); } });
}

window.addEventListener("storage", (e) => {
  if (e.key === ROTATE_KEY) turnedBoxes.forEach((b) => b.turned?.());
});

// a type's writing (/texts), fetched once per page: { ready, data } (data null until it has come, or if it can't)
const writings = new Map();
function sheetWriting(key) {
  if (!writings.has(key)) {
    const [sheet, type] = key.split("|"), w = { data: null };
    w.ready = fetch(`/api/library/${sheet}/type_${type}/texts`).then((r) => (r.ok ? r.json() : null))
      .then((d) => { w.data = d; }).catch(() => {});
    writings.set(key, w);
  }
  return writings.get(key);
}

function zoomable(box) {
  if (box.reset) return;   // already wired
  let s = 1, x = 0, y = 0, drag = null, lie = null, turn = "";
  const content = () => box.querySelector(":scope > img, :scope > svg");
  // the type sheet shown, as "sheet|type" (from the picture's address), or "" for any other picture
  const sheetKey = () => {
    const m = box.innerHTML.match(/\/api\/library\/(\w+)\/type_(\d+)/);
    return m ? `${m[1]}|${m[2]}` : "";
  };
  // where the picture lies before any zoom or turn
  const base = (c) => {
    const t = c.style.transform;
    c.style.transform = "none";
    const r = c.getBoundingClientRect();
    c.style.transform = t;
    return r;
  };
  const apply = () => {
    const c = content();
    if (!c) return;
    const key = sheetKey();
    lie = key ? sheetTurn(key) : { rot: 0, mx: 1, my: 1 };
    const { rot, mx, my } = lie;
    turn = "";
    if (rot || mx < 0 || my < 0) {
      // turned and flipped about its middle, set in the middle of the box, and fitted to it
      const b = base(c), br = box.getBoundingClientRect();
      const W = box.clientWidth, H = box.clientHeight;
      if (!b.width || !b.height || !W || !H) return;   // hidden: laid out when it shows (the box resizes then)
      const f = rot % 180 ? Math.min(W / b.height, H / b.width) : Math.min(W / b.width, H / b.height, 1);
      const cx = br.left + box.clientLeft + W / 2 - b.left, cy = br.top + box.clientTop + H / 2 - b.top;
      turn = ` translate(${cx}px, ${cy}px) scale(${mx}, ${my}) rotate(${rot}deg) scale(${f}) translate(${-b.width / 2}px, ${-b.height / 2}px)`;
    }
    c.style.transform = `translate(${x}px, ${y}px) scale(${s})${turn}`;
    showTurnButtons(key);
    layWriting(c, key);
  };

  // Turned or mirrored, the picture is shown without its writing, and the writing is laid over it the right way up,
  // each piece where it now lies, as the sheet has it.
  function layWriting(c, key) {
    const pic = c.tagName === "IMG" ? c : c.querySelector("image");
    const attr = c.tagName === "IMG" ? "src" : "href";
    let layer = box.querySelector(":scope > .zoom-texts");
    const writing = turn && key ? sheetWriting(key) : null;
    if (pic) {
      const full = pic.dataset.full || pic.getAttribute(attr);
      const bare = key && full.replace(/\/type_(\d+)\/large\.png.*$/, "/type_$1/bare.png");
      const want = turn && bare !== full && writing?.data ? bare : full;
      if (!pic.dataset.full) pic.dataset.full = full;
      if (pic.getAttribute(attr) !== want) pic.setAttribute(attr, want);
    }
    if (!writing?.data) {
      layer?.remove();
      writing?.ready.then(() => { if (turn && sheetKey() === key) apply(); });
      return;
    }
    if (!layer) {
      layer = document.createElement("div");
      layer.className = "zoom-texts";
      layer.setAttribute("aria-hidden", "true");
      box.appendChild(layer);
    }
    // picture pixels -> the picture's own layout -> as zoomed and turned -> the box
    const b = base(c), br = box.getBoundingClientRect(), { width: pw, height: ph, texts } = writing.data;
    const k = c.tagName === "IMG" ? b.width / pw : Math.min(b.width / pw, b.height / ph);
    const ox = c.tagName === "IMG" ? 0 : (b.width - pw * k) / 2, oy = c.tagName === "IMG" ? 0 : (b.height - ph * k) / 2;
    const m = new DOMMatrix(`translate(${x}px, ${y}px) scale(${s})${turn}`);
    const size = k * Math.hypot(m.a, m.b);
    const dx = b.left - br.left - box.clientLeft, dy = b.top - br.top - box.clientTop;
    layer.innerHTML = texts.map((t) => {
      const p = m.transformPoint({ x: ox + t.x * k, y: oy + t.y * k });
      return `<span style="left:${(p.x + dx).toFixed(1)}px;top:${(p.y + dy).toFixed(1)}px;font-size:${(t.size * size).toFixed(2)}px;`
        + `color:${t.color};${t.bold ? "font-weight:700;" : ""}transform:translate(-50%,-50%) rotate(${t.angle}deg)">`
        + `${t.text.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[ch]))}</span>`;
    }).join("");
  }
  box.reset = () => { s = 1; x = 0; y = 0; apply(); };
  // bring a part of the picture into view, keeping the zoom: `r` = [x0, y0, x1, y1] in the picture's own pixels
  box.reveal = (r) => {
    if (turn) {   // the part as it lies once turned
      const m = new DOMMatrix(turn), pts = [[r[0], r[1]], [r[2], r[1]], [r[0], r[3]], [r[2], r[3]]].map(([px, py]) => m.transformPoint({ x: px, y: py }));
      r = [Math.min(...pts.map((p) => p.x)), Math.min(...pts.map((p) => p.y)), Math.max(...pts.map((p) => p.x)), Math.max(...pts.map((p) => p.y))];
    }
    const w = box.clientWidth, h = box.clientHeight;
    if (r[0] * s + x >= 0 && r[2] * s + x <= w && r[1] * s + y >= 0 && r[3] * s + y <= h) return;
    x = w / 2 - s * (r[0] + r[2]) / 2;
    y = h / 2 - s * (r[1] + r[3]) / 2;
    apply();
  };

  // the turn buttons, put back whenever the box's picture is replaced
  function showTurnButtons(key) {
    let bar = box.querySelector(":scope > .zoom-turn");
    if (!key) { bar?.remove(); return; }
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "zoom-turn";
      bar.innerHTML = `<button type="button" data-turn="-90" title="Turn the sheet's picture anticlockwise" aria-label="Turn anticlockwise">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 8.5A6 6 0 1 1 4.3 12"/><path d="M4.5 3.5v5h5"/></svg></button>
        <button type="button" data-turn="90" title="Turn the sheet's picture clockwise" aria-label="Turn clockwise">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15 8.5A6 6 0 1 0 15.7 12"/><path d="M15.5 3.5v5h-5"/></svg></button>
        <button type="button" data-turn="mx" title="Mirror the sheet's picture left to right" aria-label="Mirror left to right">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.5v15" stroke-dasharray="2 2"/><path d="M7.5 5.5L3 14.5h4.5z"/><path d="M12.5 5.5l4.5 9h-4.5z"/></svg></button>
        <button type="button" data-turn="my" title="Flip the sheet's picture upside down" aria-label="Flip upside down">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2.5 10h15" stroke-dasharray="2 2"/><path d="M5.5 7.5L14.5 3v4.5z"/><path d="M5.5 12.5l9 4.5v-4.5z"/></svg></button>
        <button type="button" data-turn="reset" class="zoom-turn-reset" title="Back to how the sheet shows it" aria-label="Back to how the sheet shows it">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15"/></svg></button>`;
      box.appendChild(bar);
    }
    const changed = !!lie.rot || lie.mx < 0 || lie.my < 0;
    bar.classList.toggle("on", changed);
    bar.querySelector('[data-turn="mx"]').setAttribute("aria-pressed", String(lie.mx < 0));
    bar.querySelector('[data-turn="my"]').setAttribute("aria-pressed", String(lie.my < 0));
    bar.title = changed ? [lie.rot && `turned ${lie.rot}°`, lie.mx < 0 && "mirrored", lie.my < 0 && "flipped"].filter(Boolean)
      .join(", ").replace(/^./, (c) => c.toUpperCase()) + "; it stays this way for this type everywhere" : "";
  }
  box.addEventListener("click", (e) => {
    const b = e.target.closest(".zoom-turn button");
    if (!b) return;
    const key = sheetKey();
    if (!key) return;
    const t = sheetTurn(key), what = b.dataset.turn;
    if (what === "reset") setSheetTurn(key, { rot: 0, mx: 1, my: 1 });
    else if (what === "mx" || what === "my") setSheetTurn(key, { ...t, [what]: -t[what] });
    else setSheetTurn(key, { ...t, rot: ((t.rot + Number(what)) % 360 + 360) % 360 });
  });
  box.turned = (key) => { if (!key || key === sheetKey()) box.reset(); };
  turnedBoxes.add(box);
  new MutationObserver(() => { if (!box.querySelector(":scope > .zoom-turn") || content()) apply(); })
    .observe(box, { childList: true });
  box.addEventListener("load", apply, true);   // the picture's size is known once it has loaded
  new ResizeObserver(() => apply()).observe(box);

  box.addEventListener("wheel", (e) => {
    const c = content();
    if (!c) return;
    e.preventDefault();
    const px = e.clientX - base(c).left - x, py = e.clientY - base(c).top - y;   // pointer from the zoomed origin
    const k = Math.exp(-e.deltaY * 0.0015);
    const ns = Math.min(12, Math.max(1, s * k));
    const f = ns / s;
    x -= px * (f - 1);
    y -= py * (f - 1);
    s = ns;
    if (s === 1) { x = 0; y = 0; }
    apply();
  }, { passive: false });
  box.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || !content() || e.target.closest(".zoom-turn")) return;
    drag = { sx: e.clientX - x, sy: e.clientY - y };
    box.setPointerCapture(e.pointerId);
    box.classList.add("dragging");
  });
  box.addEventListener("pointermove", (e) => { if (drag) { x = e.clientX - drag.sx; y = e.clientY - drag.sy; apply(); } });
  const stop = () => { drag = null; box.classList.remove("dragging"); };
  box.addEventListener("pointerup", stop);
  box.addEventListener("pointercancel", stop);
  box.addEventListener("dblclick", (e) => { if (!e.target.closest(".zoom-turn")) box.reset(); });
  apply();
}
