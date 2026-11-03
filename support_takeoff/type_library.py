"""Builds a type library from a typical-support PDF: every TYPE n, its dimension letters,
its fitting symbols, and a crop image of its drawing for visual checking.

Sheets are divided into cells by long black lines; each `TYPE n` label belongs to the cell around it.
Within a cell, the dimension letters are the unbroken run A, B, Câ€¦ (Type 24 runs Aâ€“P); any other
letters (X, Y, Z, W, X/Z, lowercase x/zâ€¦) are fitting symbols from the legend.
"""
import hashlib
import json
import re
import string
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf

from . import config
from .sheet_reader import _Page, read_template, sheet_scale, sheet_sizes

# Raised whenever the sheet reader reads sheets differently; kept libraries are then read again from their PDF.
READER_VERSION = 8   # 2: member sizes (41.3 / 50 / 100 mm), brackets over members, members drawn in pieces
                     # 3: each view's drawing kept whole; channel edges before plate edges at the same tip
                     # 4: a tip where one channel's end butts against another's face measures to that face
                     # 5: end clamps and boxes on one member's end kept as fittings
                     # 6: plates drawn as quads; bracket stubs beside a member; inferred tips prefer channels
                     # 7: short dimensions drawn with their arrows outside, pointing in at each other
                     # 8: each letter's dimension line and label kept for highlighting

LABEL = re.compile(r"^TYPE[-\s]?(\d+)$", re.I)
LETTERISH = re.compile(r"^[A-Za-z]\*?$|^[A-Za-z](?:/[A-Za-z])+$")
MIN_LABEL_SIZE = 25      # pt; TYPE labels are drawn far larger than any other text
LONG_LINE = 0.25         # a divider spans at least this share of the page's short side
MARGIN = 0.05            # fallback border strip (grid-reference letters) when no drawing border is found
IMAGE_PX = 900           # longer side of the crop images


@dataclass
class TypeEntry:
    type: int
    page: int
    bbox: list[float]          # cell, unrotated PDF coordinates
    dims: list[str]
    fittings: list[str]
    starred: list[str]         # dims drawn with an asterisk (e.g. C*), which the sheet notes qualify
    image: str
    template: dict             # views, elements and how each letter is measured (sheet_reader.Template)


def _long_lines(page) -> tuple[list, list]:
    limit = LONG_LINE * min(page.mediabox.width, page.mediabox.height)
    horizontal, vertical = [], []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] != "l":
                continue
            p, q = item[1], item[2]
            if abs(p.y - q.y) < 1 and abs(p.x - q.x) > limit:
                horizontal.append((p.y, min(p.x, q.x), max(p.x, q.x)))
            elif abs(p.x - q.x) < 1 and abs(p.y - q.y) > limit:
                vertical.append((p.x, min(p.y, q.y), max(p.y, q.y)))
    return horizontal, vertical


def _frame(page) -> tuple[float, float, float, float]:
    """The drawing border: the smallest outline covering most of the sheet (the grid letters sit outside it)."""
    box = page.mediabox
    borders = [d["rect"] for d in page.get_drawings()
               if d["rect"].width > 0.6 * box.width and d["rect"].height > 0.6 * box.height
               and d["rect"].width < 0.99 * box.width]
    if borders:
        r = min(borders, key=lambda r: r.width * r.height)
        return r.x0, r.y0, r.x1, r.y1
    return (box.x0 + MARGIN * box.width, box.y0 + MARGIN * box.height,
            box.x1 - MARGIN * box.width, box.y1 - MARGIN * box.height)


def _center_in(word, rect: pymupdf.Rect) -> bool:
    return rect.contains(pymupdf.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2))


def _content(cell: pymupdf.Rect, label: pymupdf.Rect, boxes: list[pymupdf.Rect], words) -> pymupdf.Rect:
    """Tight box around a type's drawing inside its cell (ignores the TYPE label and the cell's own border)."""
    parts = [b for b in boxes if cell.contains(b) and b.width < 0.9 * cell.width and b.height < 0.9 * cell.height
             and not b.intersects(label)]
    parts += [pymupdf.Rect(w[:4]) for w in words if _center_in(w, cell) and not pymupdf.Rect(w[:4]).intersects(label)]
    if not parts:
        return cell
    box = pymupdf.Rect(parts[0])
    for b in parts[1:]:
        box |= b
    pad = 0.03 * max(cell.width, cell.height)
    return (box + (-pad, -pad, pad, pad)) & cell


def _cell(cx: float, cy: float, horizontal, vertical, frame) -> pymupdf.Rect:
    """Nearest divider on each side of a point that actually spans across it."""
    x0, y0, x1, y1 = frame
    for x, lo, hi in vertical:
        if lo <= cy <= hi:
            if x < cx:
                x0 = max(x0, x)
            else:
                x1 = min(x1, x)
    for y, lo, hi in horizontal:
        if lo <= cx <= hi:
            if y < cy:
                y0 = max(y0, y)
            else:
                y1 = min(y1, y)
    return pymupdf.Rect(x0, y0, x1, y1)


def _labels(words) -> list[tuple[int, pymupdf.Rect]]:
    found = []
    for i, w in enumerate(words):
        rect = pymupdf.Rect(w[:4])
        if max(rect.width, rect.height) < MIN_LABEL_SIZE:
            continue
        m = LABEL.match(w[4])
        if m:
            found.append((int(m.group(1)), rect))
        elif w[4].upper() == "TYPE" and i + 1 < len(words):
            nxt = words[i + 1]
            if nxt[5:7] == w[5:7] and nxt[4].isdigit():
                found.append((int(nxt[4]), rect | pymupdf.Rect(nxt[:4])))
    return found


def _split_letters(tokens: list[str]) -> tuple[list[str], list[str], list[str]]:
    plain = {t.rstrip("*") for t in tokens if len(t.rstrip("*")) == 1}
    dims = []
    for letter in string.ascii_uppercase:
        if letter not in plain:
            break
        dims.append(letter)
    starred = sorted({t.rstrip("*") for t in tokens if t.endswith("*") and t.rstrip("*") in dims})
    fittings = sorted({t for t in tokens if t.rstrip("*") not in dims})
    return dims, fittings, starred


def build_library(pdf_path: Path, support_class: str, out_dir: Path | None = None, on_progress=None) -> dict:
    """`on_progress(done, total, text)`: called as each page, then each type, is read. The total is the pages plus
    the types, so the bar moves evenly through both steps."""
    out_dir = out_dir or config.LIBRARY_DIR / support_class
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("type_*.png"):
        old.unlink()
    doc = pymupdf.open(pdf_path)
    entries: dict[int, TypeEntry] = {}
    report = on_progress or (lambda *_: None)
    # the type labels are found from the text alone, which is quick: count them first so the total is known
    total = len(doc) + len({t for page in doc for t, _ in _labels(page.get_text("words", sort=False))})
    readers = []
    for n, page in enumerate(doc):
        readers.append(_Page(page))
        report(n + 1, total, f"Reading page {n + 1} of {len(doc)}")
    scales = [sheet_scale(r.words) or 15.0 for r in readers]
    sizes = sheet_sizes(list(zip(readers, scales)))
    for page_no, page in enumerate(doc):
        words = page.get_text("words", sort=False)
        horizontal, vertical = _long_lines(page)
        frame = _frame(page)
        boxes = [d["rect"] for d in page.get_drawings()]
        reader, scale = readers[page_no], scales[page_no]
        for type_no, label in _labels(words):
            if type_no in entries:  # the external PDF repeats a sheet
                continue
            cell = _cell((label.x0 + label.x1) / 2, (label.y0 + label.y1) / 2, horizontal, vertical, frame)
            tokens = [w[4] for w in words if LETTERISH.match(w[4]) and _center_in(w, cell)
                      and not pymupdf.Rect(w[:4]).intersects(label)]
            dims, fittings, starred = _split_letters(tokens)
            shown = _content(cell, label, boxes, words) * page.rotation_matrix
            zoom = IMAGE_PX / max(shown.width, shown.height)
            image = f"type_{type_no}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=shown).save(out_dir / image)
            template = asdict(read_template(reader, cell, dims, scale, sizes))
            entries[type_no] = TypeEntry(type_no, page_no + 1, [round(v, 1) for v in cell], dims, fittings,
                                         starred, image, template)
            report(len(doc) + len(entries), total,
                   f"Reading the types: Type {type_no}, {len(entries)} of {total - len(doc)}")
    library = {
        "class": support_class,
        "source": pdf_path.name,
        "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "reader": READER_VERSION,
        "sizes": sizes,
        "types": [asdict(entries[t]) for t in sorted(entries)],
    }
    (out_dir / "library.json").write_text(json.dumps(library, indent=1), encoding="utf-8")
    return library


def load_library(support_class: str, on_progress=None) -> dict | None:
    """The kept library; read again from its kept PDF when it was read by an older version of the reader
    (`on_progress`: as for build_library, while it is read again)."""
    path = config.LIBRARY_DIR / support_class / "library.json"
    if not path.is_file():
        return None
    library = json.loads(path.read_text(encoding="utf-8"))
    pdf = path.parent / "source.pdf"
    if library.get("reader") != READER_VERSION and pdf.is_file():
        source = library.get("source", pdf.name)
        library = build_library(pdf, support_class, path.parent, on_progress)
        library["source"] = source
        path.write_text(json.dumps(library, indent=1), encoding="utf-8")
    return library
