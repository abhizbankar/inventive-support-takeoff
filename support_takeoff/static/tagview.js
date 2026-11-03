"use strict";

// What one tag's check shows: in the popup on the results page (app.js) and in the tag's own window (tag.js).
const TagView = (() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const SHEETS = ["internal", "external"];
  const className = (cls) => ({ internal: "Internal", external: "External" }[cls] || "");

  const inReport = (r) => r.status === "OK" || (r.status === "TYPE MISMATCH" && r.confidence !== "check");

  // `library`: { internal, external } as /api/library/{sheet} gives them (null when not loaded).
  function sheetFigure(type, caption, sheet, library) {
    if (!library[sheet]?.types.some((t) => t.type === type)) return "";
    // the sharp picture, so it stays clear when zoomed; the small one if it can't be made
    return `<figure class="figure"><figcaption>${caption}</figcaption>
      <div class="paper zoom"><img src="/api/library/${sheet}/type_${type}/large.png" draggable="false"
        onerror="this.onerror=null;this.src='/api/library/${sheet}/type_${type}.png'"
        alt="Type ${esc(type)} on the ${sheet} type sheet"></div></figure>`;
  }

  // Each measured side as a dimension line, its width scaled to its value; more sides, shorter lines, so they
  // stay on one row.
  function dims(r) {
    const entries = Object.entries(r.dims);
    if (!entries.length) return "";
    const max = Math.max(...entries.map(([, v]) => v));
    const room = Math.max(150, Math.min(320, (980 - (entries.length - 1) * 32) / entries.length));
    return entries.map(([letter, value]) => {
      const width = Math.round(room * 0.45 + (value / max) * room * 0.55);
      const exact = r.exact[letter];
      const extra = exact != null && exact !== value ? ` (${exact})` : "";
      return `<div class="dim"><div class="dim-track" style="width:${width}px"><span class="dim-ext"></span><span class="dim-line"></span>
        <span class="dim-value">${esc(value)}<small>mm${esc(extra)}</small></span></div><span class="dim-letter">${esc(letter)}</span></div>`;
    }).join("");
  }

  function how(r) {
    const parts = Object.keys(r.exact).map((letter) => {
      const items = (r.checks[letter] || []).map(([what, ok]) =>
        `<li class="${ok ? "" : "no"}">${ok ? "Agrees with" : "Disagrees with"} ${esc(what)}</li>`);
      if (!items.length) items.push(`<li class="info">Measured once; no other view shows these edges</li>`);
      if (r.inferred[letter]) items.push(`<li class="info">${esc(r.inferred[letter])}</li>`);
      return `<h3>${esc(letter)}: exactly ${esc(r.exact[letter])} mm</h3><ul>${items.join("")}</ul>`;
    });
    if (r.notes.length) parts.push(`<p>${r.notes.map(esc).join("<br>")}</p>`);
    return parts.join("");
  }

  // [tone, text]; `sheet`: the type sheet the tag was checked against.
  function verdict(r, sheet) {
    const listed = r.client_type;
    switch (r.status) {
      case "OK": return r.auto_confirmed
        ? ["warn", `In the report as Type ${r.dwg_type}, confirmed with Confirm all: not looked at one by one.`]
        : ["ok", `Matches Type ${r.dwg_type} on the sheet. Measured and in the report.`];
      case "TYPE MISMATCH": return ["bad", inReport(r)
        ? `This is Type ${r.dwg_type}, but the client list says Type ${listed}. It goes in the report as Type ${r.dwg_type}.`
        : `This is Type ${r.dwg_type}, but the client list says Type ${listed}. Do it by hand.`];
      case "NOT AN EXACT MATCH": return ["warn", `Doesn't match Type ${r.dwg_type} on the sheet exactly. Do it by hand.`];
      case "NOT RECOGNISED": return ["warn", r.notes[0]?.startsWith("Matches no type")
        ? `${r.notes[0]} (listed as Type ${listed}).`
        : `No type on the sheet matches this drawing (listed as Type ${listed}). Do it by hand.`];
      case "TYPE NOT ON SHEET": return ["warn", `Type ${listed} isn't on the ${sheet} type sheet. Do it by hand.`];
      case "WRONG SHEET": return ["bad", `${r.notes[0]}. Check Internal/External for this tag in the client list; it isn't measured until then.`];
      case "OTHER SHEET": return ["muted", `${r.notes[0]}. It isn't checked in this run.`];
      case "NO DWG": return ["warn", "There's no drawing for this tag in the folder."];
      case "DWG NOT IN LIST": return ["warn", `${r.notes[0] || "This tag isn't in the client list"}.`];
      case "READ FAILED": return ["warn", "This drawing couldn't be opened."];
      case "UNIQUE – SKIPPED": return ["muted", r.notes[0] ? `${r.notes[0]}.`
        : "Unique support: the client list marks it UNIQUE, so it isn't checked."];
      default: return ["muted", r.status];
    }
  }

  // The verdict with its reason, as one line.
  function verdictText(r, sheet) {
    const [tone, text] = verdict(r, sheet);
    const why = ["NOT AN EXACT MATCH", "READ FAILED"].includes(r.status) && r.notes.length ? ` ${r.notes[0]}.` : "";
    return [tone, text + why];
  }

  // The drawing (an empty box with id `svgId`, filled by the caller) and the sheet's type pictures.
  function figures(r, { sheet, both, library, svgId }) {
    const figs = [];
    if (r.has_drawing) {
      figs.push(`<figure class="figure wide"><figcaption><strong>The drawing</strong>, with what was measured</figcaption>
        <div class="modelspace zoom" id="${svgId}"><span class="msg">Drawing…</span></div></figure>`);
    }
    // With both sheets, say which sheet each picture is from; a wrong-sheet drawing is the other sheet's type.
    const drawnSheet = r.status === "WRONG SHEET" ? SHEETS.find((s) => s !== sheet) : sheet;
    const named = (s) => (both ? `${className(s)} ` : "");
    if (r.dwg_type) {
      figs.push(sheetFigure(r.dwg_type, `<strong>${named(drawnSheet)}Type ${esc(r.dwg_type)}</strong> on the sheet`, drawnSheet, library));
    }
    if (typeof r.client_type === "number" && (r.client_type !== r.dwg_type || drawnSheet !== sheet)) {
      figs.push(sheetFigure(r.client_type, `<strong>${named(sheet)}Type ${esc(r.client_type)}</strong>, as listed`, sheet, library));
    }
    return figs.filter(Boolean);
  }

  // The tags the results page is showing (its filter and search), for stepping through them in the tag's window.
  const listKey = (job) => `support-takeoff:list:${job}`;
  function saveList(job, list) {
    try { localStorage.setItem(listKey(job), JSON.stringify(list)); } catch { /* storage off: the window steps through every tag */ }
  }
  function loadList(job) {
    try { return JSON.parse(localStorage.getItem(listKey(job)) || "null"); } catch { return null; }
  }

  return { inReport, dims, how, verdict, verdictText, figures, saveList, loadList, listKey };
})();
