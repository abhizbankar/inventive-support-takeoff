"""Local web app: upload the type PDF, the client list and the DWGs, watch the check run, download the report."""
import json
import mimetypes
import os
import queue
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, check, config, mark, report, teach
from .analyze.arrange import Turn
from .analyze.drawing import analyze_drawing, to_exact
from .analyze.measure import can_match, current_line_up, line_up_fits, measure_with, shape_key, sizes_of, solve_line_up
from .batch import judge_tag, plan_batch, run_batch
from .check import TagResult, check_tag
from .client_list import UNIQUE, read_client_list
from .preview import offered as preview_offered
from .preview import render_svg
from .reader.list_parser import parse_list_output
from .type_library import build_library, load_library

mimetypes.add_type("font/woff2", ".woff2")   # Windows doesn't always know it, and the page font is one
app = FastAPI(title=config.APP_NAME, version=__version__)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.middleware("http")
async def revalidate_pages(request, call_next):
    """The pages and their scripts are checked for a newer copy on every load (cheap: unchanged files answer 304),
    so after an update the browser never runs an old script against a new page."""
    response = await call_next(request)
    if request.url.path.startswith("/static/") or not request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@dataclass
class Job:
    id: str
    support_class: str
    report_name: str
    folder: Path
    client_path: Path
    dwgs: list[Path]
    existing_report: Path | None = None
    sheet_hint: dict | None = None  # set when the drawings don't fit the chosen type sheet
    list_match: dict | None = None  # how many drawings are in the client list (see _list_match)
    state: str = "queued"           # queued, running, done, failed
    total: int = 0
    done: int = 0
    results: dict[str, TagResult] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    error: str = ""
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    taught: set = field(default_factory=set)   # (sheet, type) taught by marking in this check: once per type
    lock: threading.Lock = field(default_factory=threading.Lock)

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            rows = [self.results[t] for t in self.order[since:]]
            counts = Counter(r.status for r in self.results.values())
            elapsed = (self.finished or time.time()) - self.started if self.started else 0
            return {"id": self.id, "state": self.state, "total": self.total, "done": self.done,
                    "error": self.error, "report_name": self.report_name, "support_class": self.support_class,
                    "elapsed": round(elapsed, 1), "counts": counts, "since": since, "next": len(self.order),
                    "rows": [r.to_dict() for r in rows], "queued_behind": _queued_behind(self),
                    "sheet_hint": self.sheet_hint, "list_match": self.list_match}


JOBS: dict[str, Job] = {}
WORK: "queue.Queue[Job]" = queue.Queue()


def _queued_behind(job: Job) -> int:
    return sum(1 for j in JOBS.values() if j.state == "queued" and j.created < job.created) if job.state == "queued" else 0


def _worker() -> None:
    """One job at a time: each job already runs POOL_SIZE consoles, so jobs never run side by side."""
    while True:
        job = WORK.get()
        job.state, job.started = "running", time.time()
        try:
            client = read_client_list(job.client_path)
            both = job.support_class == BOTH
            libraries = {}
            for cls in (config.CLASSES if both else (job.support_class,)):
                library = load_library(cls)
                if not library:
                    raise RuntimeError(f"Load the {cls} type sheet first")
                libraries[cls] = teach.with_taught({t["type"]: t for t in library["types"]}, cls)

            def on_result(result: TagResult, done: int, total: int):
                with job.lock:
                    job.results[result.tag] = result
                    job.order.append(result.tag)
                    job.done, job.total = done, total

            final = run_batch(job.dwgs, client, libraries, config.find_accoreconsole(), config.POOL_SIZE, on_result)
            hint = None if both else _sheet_hint(job.support_class, final)
            with job.lock:
                job.sheet_hint = hint
                job.list_match = _list_match(client, final)
                job.order = [r.tag for r in final]   # client-list order once everything is in
                job.state = "done"
        except Exception as exc:
            job.state, job.error = "failed", str(exc)
        finally:
            job.finished = time.time()
            # The uploaded copies stay until the app closes, so the results page can open them;
            # read-only, so nobody saves work into a copy by mistake.
            for path in job.dwgs:
                if path.is_file():
                    path.chmod(stat.S_IREAD)
            WORK.task_done()


def _list_match(client, final: list[TagResult]) -> dict:
    """How many of the drawings are in the client list, with one tag of each, for when they don't belong together."""
    listed = {t.tag for t in client.tags}
    drawings = [r for r in final if r.status != check.NO_DWG]
    return {"listed": len(client.tags), "drawings": len(drawings),
            "in_list": sum(r.tag in listed for r in drawings),
            "list_example": client.tags[0].tag if client.tags else "",
            "drawing_example": drawings[0].tag if drawings else ""}


BOTH = "both"   # both sheets: each tag against the sheet its row names, or the one its drawing fits


def _sheet_hint(support_class: str, results: list[TagResult]) -> dict | None:
    """When fewer than half the drawings are the type the client list gives them, the wrong type sheet was
    probably chosen (internal tags against the external sheet, say). Say so, and say whether the other sheet
    fits. The geometry is cached, so checking against the other sheet takes milliseconds."""
    drawn = [r for r in results if r.sha256 and r.status != check.OTHER_SHEET]

    def fits(r: TagResult) -> bool:
        # held back for a look (a look-alike type, values to confirm) still fits the listed type on this sheet
        return r.status == check.OK or (r.status == check.CHECK and r.dwg_type is not None and r.dwg_type == r.client_type)
    agree = sum(map(fits, drawn))
    if len(drawn) < 3 or agree * 2 >= len(drawn):
        return None
    other = next(c for c in config.CLASSES if c != support_class)
    hint = {"class": support_class, "agree": agree, "drawings": len(drawn), "other": other, "other_agree": None}
    library = load_library(other)
    if library:
        types = {t["type"]: t for t in library["types"]}
        other_agree = 0
        for r in drawn:
            cached = config.CACHE_DIR / f"{r.sha256}.txt"
            if cached.is_file():
                again = check_tag(r.tag, r.client_type, parse_list_output(cached.read_text(encoding="utf-8")), types)
                other_agree += fits(again)
        hint["other_agree"] = other_agree
    return hint


def _rmtree(path: Path) -> None:
    """Delete a folder, including the read-only drawing copies in it."""
    def clear_and_retry(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)
    if path.exists():
        shutil.rmtree(path, onexc=clear_and_retry)


# Jobs live in memory, so folders left by an earlier session can never be downloaded again.
try:
    _rmtree(config.JOBS_DIR)
except OSError:
    pass
threading.Thread(target=_worker, daemon=True, name="job-worker").start()


# A type sheet being read (uploaded, or read again after an update), per class: how far it has got, for the page's
# progress bar. Gone once the reading ends.
READING: dict[str, dict] = {}


def _reading(support_class: str, read):
    """`read(on_progress)`, with its progress kept in READING while it runs."""
    def report(done: int, total: int, text: str) -> None:
        READING[support_class] = {"state": "reading", "done": done, "total": total, "text": text}
    try:
        return read(report)
    finally:
        READING.pop(support_class, None)


def _load(support_class: str) -> dict | None:
    return _reading(support_class, lambda report: load_library(support_class, report))


def _check_class(support_class: str) -> str:
    if support_class not in config.CLASSES:
        raise HTTPException(404, f"Unknown class '{support_class}'")
    return support_class


def _save_upload(upload: UploadFile, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as fh:
        shutil.copyfileobj(upload.file, fh)
    return target


def _library_summary(support_class: str) -> dict | None:
    """The library as the page needs it: per type, which letters the sheet shows how to measure."""
    lib = _load(support_class)
    if not lib:
        return None
    # The sheet is kept between sessions; the page shows when it was loaded so a kept sheet isn't a surprise.
    lib["loaded"] = time.strftime("%Y-%m-%d", time.localtime((config.LIBRARY_DIR / support_class / "library.json").stat().st_mtime))
    shapes: dict[tuple, list[int]] = {}
    for t in lib["types"]:
        if can_match(t["template"]):
            shapes.setdefault(shape_key(t["template"]), []).append(t["type"])
    for t in lib["types"]:
        template = t.pop("template", {})
        dims = {d["letter"]: d for d in template.get("dims", [])}
        readable = [l for l in t["dims"] if l in dims and None not in dims[l]["edges"]]
        t["inferred"] = [l for l in readable if any(e.get("inferred") for e in dims[l]["edges"])]
        t["unreadable"] = [l for l in t["dims"] if l not in readable]
        t["recognised"] = can_match(template)
        # letters the review can only light up by their label: the sheet reader found no dimension line for them
        t["highlight_missing"] = [l for l in t["dims"] if not (dims.get(l) or {}).get("mark")]
        # types whose pictures have the same channels and plates: a drawing of one fits the others too
        t["same_shape"] = [n for n in shapes.get(shape_key(template), []) if n != t["type"]] if t["recognised"] else []
    return lib


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((config.STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/types", response_class=HTMLResponse)
def types_page() -> HTMLResponse:
    """Every type on the loaded sheets, Internal, External or both side by side."""
    return HTMLResponse((config.STATIC_DIR / "types.html").read_text(encoding="utf-8"))


@app.get("/api/status")
def status() -> dict:
    reader = config.find_reader()
    hint = None
    if not reader:
        hint = ("AutoCAD LT can't read drawings headless. Install the free DWG TrueView." if config.autocad_lt_installed()
                else "Not found: install AutoCAD or the free DWG TrueView")
    return {
        "version": __version__,
        "app_name": config.APP_NAME,
        "console": str(reader.exe) if reader else None,
        "console_name": reader.name if reader else None,
        "console_hint": hint,
        "pool": config.POOL_SIZE,
        "libraries": {c: (lambda lib: {"source": lib["source"], "types": len(lib["types"])} if lib else None)(
            _load(c)) for c in config.CLASSES},
    }


@app.get("/api/library/{support_class}/progress")
def library_progress(support_class: str) -> dict:
    """How far reading the type sheet has got: {state: "reading", done, total, text}, or {state: "idle"}."""
    return READING.get(_check_class(support_class), {"state": "idle"})


@app.get("/api/library/{support_class}")
def get_library(support_class: str) -> dict:
    lib = _library_summary(_check_class(support_class))
    if not lib:
        raise HTTPException(404, "No type PDF loaded for this class yet")
    return lib


@app.post("/api/library/{support_class}")
def upload_library(support_class: str, pdf: UploadFile = File(...)) -> dict:
    _check_class(support_class)
    if not (pdf.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Please choose a PDF file")
    folder = config.LIBRARY_DIR / support_class
    path = _save_upload(pdf, folder / "source.pdf")
    try:
        _reading(support_class, lambda report: build_library(path, support_class, on_progress=report))
        lib_file = folder / "library.json"
        lib = json.loads(lib_file.read_text(encoding="utf-8"))
        lib["source"] = Path(pdf.filename).name
        lib_file.write_text(json.dumps(lib, indent=1), encoding="utf-8")
    except Exception as exc:
        raise HTTPException(422, f"Could not read the PDF: {exc}") from exc
    if not lib["types"]:
        raise HTTPException(422, "No 'TYPE n' labels were found in this PDF")
    return _library_summary(support_class)


@app.delete("/api/library/{support_class}")
def remove_library(support_class: str) -> dict:
    """Forget the loaded type sheet, so the next check needs the PDF loaded again."""
    _check_class(support_class)
    if any(j.support_class == support_class and j.state in ("queued", "running") for j in JOBS.values()):
        raise HTTPException(409, "A check using this type sheet is running. Wait for it to finish.")
    shutil.rmtree(config.LIBRARY_DIR / support_class, ignore_errors=True)
    return {"removed": support_class}


@app.get("/api/library/{support_class}/type_{type_no}.png")
def library_image(support_class: str, type_no: int) -> FileResponse:
    path = config.LIBRARY_DIR / _check_class(support_class) / f"type_{type_no}.png"
    if not path.is_file():
        raise HTTPException(404, "No image for this type")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/library/{support_class}/type_{type_no}/large.png")
def library_image_large(support_class: str, type_no: int) -> FileResponse:
    """A type's picture sharp enough to zoom into: its cell on the sheet at high resolution, the empty margin
    around the drawing cut off. Made once, then kept beside the library."""
    folder = config.LIBRARY_DIR / _check_class(support_class)
    path = folder / f"type_{type_no}_large.png"
    lib = load_library(support_class)
    entry = next((t for t in (lib or {}).get("types", []) if t["type"] == type_no), None)
    pdf = folder / "source.pdf"
    if not entry or not pdf.is_file():
        raise HTTPException(404, "No picture for this type")
    sidecar = folder / f"type_{type_no}_large.json"
    if (not path.is_file() or not sidecar.is_file()
            or path.stat().st_mtime < (folder / "library.json").stat().st_mtime):
        import pymupdf
        page = pymupdf.open(pdf)[entry["page"] - 1]
        cell = pymupdf.Rect(entry["bbox"]) * page.rotation_matrix   # the cell as the page is shown (sheets lie turned)
        pix = page.get_pixmap(clip=cell, dpi=40)
        samples, n, w = pix.samples, pix.n, pix.width
        xs, ys = [], []
        for y in range(3, pix.height - 3):
            row = samples[y * pix.stride: y * pix.stride + w * n]
            for x in range(3, w - 3):
                if min(row[x * n: x * n + 3]) < 200:
                    xs.append(x)
                    ys.append(y)
        if xs:
            k = cell.width / w
            cell = pymupdf.Rect(cell.x0 + (min(xs) - 3) * k, cell.y0 + (min(ys) - 3) * k,
                                cell.x0 + (max(xs) + 3) * k, cell.y0 + (max(ys) + 3) * k)
        pix = page.get_pixmap(clip=cell, dpi=LARGE_DPI)
        pix.save(path)
        # where the picture lies on the page, so letters on the sheet can be drawn over it
        sidecar.write_text(json.dumps({"clip": list(cell), "dpi": LARGE_DPI, "width": pix.width, "height": pix.height}),
                           encoding="utf-8")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


LARGE_DPI = 300


def _sheet_text(support_class: str, type_no: int):
    """The large picture's page and placement, and the text spans that lie on it (in unrotated page coordinates)."""
    library_image_large(support_class, type_no)   # makes the picture and its placement when they're missing
    folder = config.LIBRARY_DIR / _check_class(support_class)
    placed = json.loads((folder / f"type_{type_no}_large.json").read_text(encoding="utf-8"))
    entry = next(t for t in load_library(support_class)["types"] if t["type"] == type_no)
    import pymupdf
    doc = pymupdf.open(folder / "source.pdf")
    page = doc[entry["page"] - 1]
    shown = pymupdf.Rect(placed["clip"]) * page.derotation_matrix
    spans = []
    for block in page.get_text("dict", clip=shown)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                box = pymupdf.Rect(span["bbox"])
                if span["text"].strip() and box.width > 0 and box.height > 0 and shown.contains((box.tl + box.br) / 2):
                    spans.append((span, line["dir"], box))
    return doc, page, placed, spans


@app.get("/api/library/{support_class}/type_{type_no}/texts")
def library_texts(support_class: str, type_no: int) -> dict:
    """The writing on a type's large picture: each piece's middle, size and slant there, in its pixels. The page
    shows the picture turned or mirrored without its writing (bare.png) and lays this over it the right way up."""
    import math
    _, page, placed, spans = _sheet_text(support_class, type_no)
    turn = page.rotation_matrix
    clip, dpi = placed["clip"], placed["dpi"]
    out = []
    for span, (dx, dy), box in spans:
        x, y = mark.to_image(((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2), turn, clip, dpi)
        v = _direction(turn, dx, dy)
        out.append({"text": span["text"].strip(), "x": x, "y": y, "size": span["size"] * dpi / 72,
                    "angle": round(math.degrees(math.atan2(v[1], v[0])), 1), "color": f"#{span['color']:06x}",
                    "bold": bool(span["flags"] & 16)})
    return {"width": placed["width"], "height": placed["height"], "texts": out}


def _direction(matrix, dx: float, dy: float) -> tuple[float, float]:
    """A direction turned by the matrix (its turn only, not its shift)."""
    return (dx * matrix.a + dy * matrix.c, dx * matrix.b + dy * matrix.d)


@app.get("/api/library/{support_class}/type_{type_no}/bare.png")
def library_image_bare(support_class: str, type_no: int) -> FileResponse:
    """The large picture with its writing taken out, lines and arrows kept: turned or mirrored on the page, with
    the writing laid over it the right way up."""
    folder = config.LIBRARY_DIR / _check_class(support_class)
    path = folder / f"type_{type_no}_bare.png"
    large = folder / f"type_{type_no}_large.png"
    if not path.is_file() or not large.is_file() or path.stat().st_mtime < large.stat().st_mtime:
        doc, page, placed, spans = _sheet_text(support_class, type_no)
        import pymupdf
        for _, _, box in spans:
            page.add_redact_annot(box, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        page.get_pixmap(clip=pymupdf.Rect(placed["clip"]), dpi=placed["dpi"]).save(path)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/library/{support_class}/type_{type_no}/marks")
def library_marks(support_class: str, type_no: int) -> dict:
    """Where each letter's dimension line and label sit on the large picture, in its pixels. A letter whose line
    the sheet reader didn't find has its label only."""
    library_image_large(support_class, type_no)   # makes the picture and its placement when they're missing
    folder = config.LIBRARY_DIR / _check_class(support_class)
    placed = json.loads((folder / f"type_{type_no}_large.json").read_text(encoding="utf-8"))
    entry = next(t for t in load_library(support_class)["types"] if t["type"] == type_no)
    import pymupdf
    turn = pymupdf.open(folder / "source.pdf")[entry["page"] - 1].rotation_matrix
    clip, dpi = placed["clip"], placed["dpi"]

    def box(r):
        corners = [mark.to_image(p, turn, clip, dpi) for p in ((r[0], r[1]), (r[2], r[3]), (r[0], r[3]), (r[2], r[1]))]
        xs, ys = [c[0] for c in corners], [c[1] for c in corners]
        return [min(xs), min(ys), max(xs), max(ys)]

    letters = {}
    template = entry["template"]
    for d in template.get("dims", []):
        if d.get("mark"):
            (x1, y1), (x2, y2) = (mark.to_image(p, turn, clip, dpi) for p in
                                  (d["mark"]["line"][:2], d["mark"]["line"][2:]))
            letters[d["letter"]] = {"line": [x1, y1, x2, y2], "label": box(d["mark"]["label"])}
    for letter, label in template.get("labels", {}).items():
        letters.setdefault(letter, {"line": None, "label": box(label)})
    return {"width": placed["width"], "height": placed["height"], "letters": letters}


@app.get("/api/library/{support_class}/sheet.pdf")
def library_pdf(support_class: str) -> FileResponse:
    """The type sheet PDF itself, for the browser's own viewer (#page=n opens a type's page)."""
    lib = load_library(_check_class(support_class))
    path = config.LIBRARY_DIR / support_class / "source.pdf"
    if not lib or not path.is_file():
        raise HTTPException(404, "No type PDF loaded for this class yet")
    return FileResponse(path, media_type="application/pdf", filename=lib["source"], content_disposition_type="inline",
                        headers={"Cache-Control": "no-cache"})


def _read_uploaded_list(client: UploadFile, folder: Path):
    if not (client.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "The client list must be an .xlsx file")
    path = _save_upload(client, folder / ("client" + Path(client.filename).suffix.lower()))
    try:
        return read_client_list(path)
    except Exception as exc:
        raise HTTPException(422, f"Could not read the client list: {exc}") from exc


@app.post("/api/client-check")
def client_check(client: UploadFile = File(...)) -> dict:
    """What the page says about a chosen client list before any run: its size, and whether it marks every
    tag Internal or External (needed for a run against both sheets)."""
    with tempfile.TemporaryDirectory() as tmp:
        cl = _read_uploaded_list(client, Path(tmp))
    missing = cl.without_sheet()
    counts = {c: sum(t.sheet == c for t in cl.tags) for c in config.CLASSES}
    return {"tags": len(cl.tags), "has_sheet": cl.has_sheet_column, "sheet_header": cl.headers.get("sheet"),
            "counts": counts, "missing_count": len(missing),
            "missing": [{"row": t.row, "tag": t.tag, "value": t.sheet_raw} for t in missing[:5]]}


@app.post("/api/client-template")
def client_template(client: UploadFile = File(...)) -> Response:
    """The client list back with a Sheet column (Internal / External drop-down) and the rows to fill highlighted."""
    with tempfile.TemporaryDirectory() as tmp:
        cl = _read_uploaded_list(client, Path(tmp))
        out = Path(tmp) / "template.xlsx"
        report.write_sheet_template(cl, out)
        data = out.read_bytes()
    name = f"{Path(client.filename).stem} - with Sheet column.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.post("/api/jobs")
def create_job(support_class: str = Form(...), report_name: str = Form(""),
               client: UploadFile = File(...), dwgs: list[UploadFile] = File(...),
               existing: UploadFile | None = File(None)) -> dict:
    both = support_class == BOTH
    if not both:
        _check_class(support_class)
    dwg_uploads = [f for f in dwgs if (f.filename or "").lower().endswith(".dwg")]
    if not dwg_uploads:
        raise HTTPException(400, "No .dwg files were selected")
    if not (client.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(400, "The client list must be an .xlsx file")
    if both and existing is not None and existing.filename:
        raise HTTPException(400, "Adding to an existing report works with one type sheet at a time")
    job_id = uuid.uuid4().hex[:10]
    folder = config.JOBS_DIR / job_id
    client_path = _save_upload(client, folder / ("client" + Path(client.filename).suffix.lower()))
    try:
        client_list = read_client_list(client_path)
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, f"Could not read the client list: {exc}") from exc
    saved = []
    for f in dwg_uploads:
        name = Path(f.filename.replace("\\", "/")).name
        saved.append(_save_upload(f, folder / "dwg" / name))
    existing_path = None
    if existing is not None and existing.filename:
        suffix = Path(existing.filename).suffix.lower()
        if suffix not in (".xlsx", ".ods"):
            raise HTTPException(400, "The existing report must be .xlsx or .ods")
        existing_path = _save_upload(existing, folder / f"existing{suffix}")
        try:
            report.read_report(existing_path)
        except Exception as exc:
            raise HTTPException(422, f"Could not read the existing report: {exc}") from exc
    job = Job(job_id, support_class, report.safe_filename(report_name), folder, client_path, saved, existing_path)
    JOBS[job_id] = job
    WORK.put(job)
    return {"id": job_id}


def _job(job_id: str) -> Job:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job (the app may have been restarted)")
    return job


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str, since: int = 0) -> dict:
    job = _job(job_id)
    snap = job.snapshot(since if job.state == "running" else 0)
    return snap


@app.get("/api/jobs/{job_id}/drawing/{tag}.svg")
def job_drawing(job_id: str, tag: str) -> Response:
    job = _job(job_id)
    result = job.results.get(tag)
    if not result or not result.sha256:
        raise HTTPException(404, "No drawing for this tag")
    cached = config.CACHE_DIR / f"{result.sha256}.txt"
    if not cached.is_file():
        raise HTTPException(404, "The drawing is no longer cached")
    svg = render_svg(parse_list_output(cached.read_text(encoding="utf-8")), result.drawn, result.exact)
    return Response(svg, media_type="image/svg+xml")


# ---------- review: what the tool held back, looked at once per group ----------

def _done_job(job_id: str) -> Job:
    job = _job(job_id)
    if job.state != "done":
        raise HTTPException(409, "The check has not finished yet")
    return job


def _types_for(sheet: str) -> dict[int, dict]:
    if sheet == "":
        return {}    # a drawing no sheet's type fits: it can still be measured by clicking
    library = load_library(sheet) if sheet in config.CLASSES else None
    if not library:
        raise HTTPException(404, f"No {sheet or 'type'} sheet loaded")
    return teach.with_taught({t["type"]: t for t in library["types"]}, sheet)


def _geometry(result: TagResult):
    cached = config.CACHE_DIR / f"{result.sha256}.txt"
    if not result.sha256 or not cached.is_file():
        raise HTTPException(404, "The drawing is no longer cached. Run the check again.")
    return parse_list_output(cached.read_text(encoding="utf-8"))


@app.get("/api/jobs/{job_id}/review")
def review(job_id: str, done: bool = False) -> dict:
    """The tags the tool held back, in groups that one look (or one taught rule) settles. `done`: with the tags
    "Confirm all" put in the report, in the group they were closed in (the review page shows them)."""
    job = _done_job(job_id)
    with job.lock:
        results = [job.results[t] for t in job.order]
    return {"groups": teach.review_groups(results, done)}


def _offer_sizes(result: TagResult, type_no: int | None) -> list[float] | None:
    entry = _types_for(result.sheet).get(type_no if type_no is not None else result.dwg_type)
    return sizes_of(entry["template"]) if entry else None


@app.get("/api/jobs/{job_id}/offer-list/{tag}")
def offers(job_id: str, tag: str, type: int | None = None) -> dict:
    """Every length the drawing offers (see preview.offered), and which of them the tool took for each letter."""
    job = _done_job(job_id)
    result = job.results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    offered = preview_offered(analyze_drawing(_geometry(result)), _offer_sizes(result, type))
    taken = {}
    for letter, d in result.drawn.items():
        hit = next((o["id"] for o in offered if o["view"] == d["view"] and o["axis"] == d["axis"]
                    and abs(o["c1"] - d["c1"]) < 1e-6 and abs(o["c2"] - d["c2"]) < 1e-6), None)
        if hit is not None:
            taken[letter] = hit
    return {"offers": offered, "taken": taken, "exact": result.exact}


@app.get("/api/jobs/{job_id}/offers/{tag}.svg")
def offers_drawing(job_id: str, tag: str, type: int | None = None, tracks: int = 2) -> Response:
    """The drawing with every offered length drawn as a dimension, hidden until the page shows it; `tracks`:
    room each way for that many lengths stacked (the letters, and the one pointed at)."""
    job = _done_job(job_id)
    result = job.results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    svg = render_svg(_geometry(result), offer_sizes=_offer_sizes(result, type), offer_tracks=max(2, min(tracks, 12)))
    return Response(svg, media_type="image/svg+xml")


# ---------- fix the sides: line the drawing's views up with the sheet's by hand ----------

def _views_in(raw: dict) -> dict:
    """{sheet view: {dwg, swap, sx, sy}} from the page -> line-up."""
    try:
        return {s: (v["dwg"], Turn(bool(v.get("swap")), -1 if v.get("sx", 1) < 0 else 1, -1 if v.get("sy", 1) < 0 else 1))
                for s, v in raw.items() if v and v.get("dwg") in ("top", "front", "side")}
    except (AttributeError, TypeError) as exc:
        raise HTTPException(400, "Unreadable line-up") from exc


def _views_out(views: dict) -> dict:
    return {s: {"dwg": d, "swap": t.swap, "sx": t.sx, "sy": t.sy} for s, (d, t) in views.items()}


def _describe_line_up(views: dict) -> str:
    parts = []
    for s, (d, t) in sorted(views.items()):
        how = [w for w, on in (("turned 90°", t.swap), ("mirrored left to right", t.sx < 0 and t.sy > 0),
                               ("upside down", t.sy < 0 and t.sx > 0), ("turned round 180°", t.sx < 0 and t.sy < 0)) if on]
        if d != s or how:
            parts.append(f"the drawing's {d} view as the sheet's {s} view" + (f", {' and '.join(how)}" if how else ""))
    return "; ".join(parts) or "the views as the sheet names them"


def _sides_entry(result: TagResult, type_no: int | None) -> dict:
    entry = _types_for(result.sheet).get(type_no if type_no is not None else result.dwg_type)
    if not entry:
        raise HTTPException(404, "This drawing has no type on the sheet to line it up with: pick the lengths instead")
    return entry


def _measured_values(entry: dict, analysis, views: dict) -> dict:
    res = analysis.resolution_mm
    out = {}
    for m in measure_with(entry["template"], analysis, views):
        out[m.letter] = ({"value": float(to_exact(m.value_mm, res)), "view": m.view, "axis": m.axis, "c1": m.c1, "c2": m.c2}
                         if m.value_mm is not None else {"problem": m.problem})
    return out


def _sides_payload(result: TagResult, entry: dict, views: dict, solved: bool | None = None) -> dict:
    drawing = _geometry(result)
    analysis = analyze_drawing(drawing)
    template = entry["template"]
    values = _measured_values(entry, analysis, views)
    why = line_up_fits(template, analysis, views)
    why += [f"{l} can't be measured this way: {values[l]['problem']}" for l in entry["dims"]
            if l in values and "problem" in values[l]]
    why += [f"the sheet doesn't show how {l} is measured" for l in entry["dims"] if l not in values]
    drawn = {l: v for l, v in values.items() if "value" in v}
    svg = render_svg(drawing, drawn, {l: v["value"] for l, v in drawn.items()}, offer_sizes=sizes_of(template),
                     offer_tracks=2)
    return {"views": _views_out(views), "values": values, "fits": not why, "why": why, "solved": solved,
            "described": _describe_line_up(views), "dwg_views": [v for v in ("top", "front", "side") if v in analysis.views],
            "sheet_views": [v for v in ("top", "front", "side") if v in template.get("views", {})],
            "offers": preview_offered(analysis, sizes_of(template)), "svg": svg}


@app.get("/api/jobs/{job_id}/sides/{tag}")
def sides(job_id: str, tag: str, type: int | None = None) -> dict:
    """The drawing measured as the tool lines its views up with the sheet's, to start fixing from."""
    result = _done_job(job_id).results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    entry = _sides_entry(result, type)
    return _sides_payload(result, entry, current_line_up(entry["template"], analyze_drawing(_geometry(result))))


@app.post("/api/jobs/{job_id}/sides/{tag}")
def sides_try(job_id: str, tag: str, body: dict = Body(...)) -> dict:
    """Measure again with the views lined up as given (`views`), or find the line-up under which the sheet's
    arrows put each `wanted` letter on the side clicked for it (letter -> offer id)."""
    result = _done_job(job_id).results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    entry = _sides_entry(result, body.get("type"))
    views = _views_in(body.get("views") or {})
    wanted = body.get("wanted") or {}
    if not wanted:
        return _sides_payload(result, entry, views)
    analysis = analyze_drawing(_geometry(result))
    offers = {o["id"]: o for o in preview_offered(analysis, sizes_of(entry["template"]))}
    want = {l: (offers[i]["view"], offers[i]["axis"], offers[i]["c1"], offers[i]["c2"]) for l, i in wanted.items() if i in offers}
    found = solve_line_up(entry["template"], analysis, want)
    return _sides_payload(result, entry, found or views, solved=found is not None)


@app.post("/api/jobs/{job_id}/sides/{tag}/use")
def sides_use(job_id: str, tag: str, body: dict = Body(...)) -> dict:
    """Measure this tag (and the other `tags` given, where their views line up the same way and every letter
    can be measured) with the views lined up as given. They then wait for the confirm, like any held tag."""
    job = _done_job(job_id)
    result = job.results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    type_no = body.get("type")
    entry = _sides_entry(result, type_no)
    views = _views_in(body.get("views") or {})
    note = f"Measured with its views lined up in the review: {_describe_line_up(views)}"
    done, skipped = [], []
    with job.lock:
        for t in [tag] + [t for t in body.get("tags") or [] if t != tag]:
            r = job.results.get(t)
            if not r or not r.sha256 or r.sheet != result.sheet:
                skipped.append(t)
                continue
            analysis = analyze_drawing(_geometry(r))
            values = _measured_values(entry, analysis, views)
            if line_up_fits(entry["template"], analysis, views) or any("value" not in values.get(l, {}) for l in entry["dims"]):
                skipped.append(t)
                continue
            res = analysis.resolution_mm
            teach.set_values(r, {l: (to_exact(v["value"], res), {k: v[k] for k in ("view", "axis", "c1", "c2")})
                                 for l, v in values.items() if "value" in v}, type_no or r.dwg_type, note)
            done.append(t)
    if tag not in done:
        raise HTTPException(422, "Its views don't line up with the sheet's this way: every letter must be measured first")
    return {"measured": done, "skipped": skipped}


@app.get("/review", response_class=HTMLResponse)
def review_page() -> HTMLResponse:
    """One group of held-back tags on a page of its own: check and confirm, or pick the lengths."""
    return HTMLResponse((config.STATIC_DIR / "review.html").read_text(encoding="utf-8"))


@app.get("/tag", response_class=HTMLResponse)
def tag_page() -> HTMLResponse:
    """One tag of a check in a window of its own: the drawing and the type sheet full size, side by side."""
    return HTMLResponse((config.STATIC_DIR / "tag.html").read_text(encoding="utf-8"))


@app.post("/api/jobs/{job_id}/teach")
def teach_letters(job_id: str, body: dict = Body(...)) -> dict:
    """Edges clicked on one drawing for some letters. When the drawing fits its type, they become the type's
    rule for those letters and every held-back tag of the type is measured again with it; otherwise they
    measure this drawing only. Nothing goes in the report until it's confirmed."""
    job = _done_job(job_id)
    tag, type_no, picks = body.get("tag"), body.get("type"), body.get("picks") or {}
    result = job.results.get(tag)
    if not result or not picks:
        raise HTTPException(400, "Say which tag and click the edges first")
    types = _types_for(result.sheet)
    entry = types.get(type_no)
    analysis = analyze_drawing(_geometry(result))
    dims, why = teach.rules_from_picks(entry["template"], analysis, picks) if entry else ({}, "")
    if dims:
        teach.save_rules(result.sheet, type_no, dims)
        return {"mode": "rule", "letters": sorted(dims), "measured_again": _measure_type_again(job, result.sheet, type_no)}
    values, problem = teach.values_from_picks(analysis, picks, sizes_of(entry["template"]) if entry else None)
    if not values:
        raise HTTPException(422, problem)
    with job.lock:
        teach.set_values(result, values, type_no)
    return {"mode": "values", "why": why, "values": {k: float(v) for k, (v, _) in values.items()}}


def _measure_type_again(job: Job, sheet: str, type_no: int, skip: frozenset = frozenset()) -> list[str]:
    """Every held-back tag of the type measured again with what was just taught. Tags confirmed or marked by hand
    keep their values."""
    types = _types_for(sheet)
    again = []
    with job.lock:
        for t in job.order:
            r = job.results[t]
            same_type = type_no in (r.client_type, r.dwg_type)
            if (t in skip or r.sheet != sheet or not same_type or r.confidence == "confirmed" or r.marked
                    or r.status == check.UNIQUE_SKIPPED or not r.sha256):
                continue
            fresh = check_tag(t, r.client_type, _geometry(r), types)
            fresh.sl_no, fresh.deck, fresh.sha256, fresh.sheet = r.sl_no, r.deck, r.sha256, r.sheet
            job.results[t] = fresh
            again.append(t)
    return again


# ---------- mark the sides: two points on the drawing, then the letter ----------

def _mark_type(result: TagResult, type_no: int | None) -> tuple[int | None, dict | None]:
    """The type whose letters the tag is marked with: the one asked for, else the drawing's, else the listed one."""
    if type_no is None:
        type_no = result.dwg_type if result.dwg_type is not None else (
            result.client_type if isinstance(result.client_type, int) else None)
    entry = _types_for(result.sheet).get(type_no) if result.sheet and type_no is not None else None
    return type_no, entry


def _as_type(result: TagResult, type_no: int | None, entry: dict | None, drawing) -> TagResult:
    """The tag measured as `type_no`: the tool's own result when that is the type it took the drawing for; else the
    drawing measured afresh as that type, or nothing measured when the drawing doesn't fit it."""
    if entry is None or type_no == result.dwg_type:
        return result
    alt = check_tag(result.tag, type_no, drawing, _types_for(result.sheet))
    return alt if alt.dwg_type == type_no else TagResult(result.tag, result.client_type, result.status)


def _type_choices(result: TagResult) -> list[dict]:
    """The types the tag is said to be, for the engineer to choose between: the tool's match, the listed type, a
    type that fits it exactly, and other types its channels fit."""
    types = _types_for(result.sheet) if result.sheet else {}
    why: dict[int, list[str]] = {}

    def add(type_no, text):
        if isinstance(type_no, int) and type_no in types and text not in why.setdefault(type_no, []):
            why[type_no].append(text)

    add(result.dwg_type, "the drawing's match")
    add(result.client_type, "listed")
    for m in re.finditer(r"Type (\d+) on the sheet matches it exactly|also fits Type (\d+) exactly", " | ".join(result.notes)):
        add(int(m.group(1) or m.group(2)), "fits exactly")
    for t in result.candidates[:3]:
        if t not in why:
            add(t, "its channels fit")
    return [{"type": t, "why": ", ".join(w)} for t, w in why.items()]


def _mark_result(job_id: str, tag: str) -> tuple[Job, TagResult]:
    job = _done_job(job_id)
    result = job.results.get(tag)
    if not result:
        raise HTTPException(404, "Unknown tag")
    return job, result


@app.get("/api/jobs/{job_id}/mark/{tag}")
def mark_tag(job_id: str, tag: str, type: int | None = None) -> dict:
    """The drawing with its points, and each letter's value and how far it is trusted."""
    _, result = _mark_result(job_id, tag)
    type_no, entry = _mark_type(result, type)
    drawing = _geometry(result)
    sizes = sizes_of(entry["template"]) if entry else None
    letters = entry["dims"] if entry else sorted(result.dims)
    shown = _as_type(result, type_no, entry, drawing)   # another type than the tool's: measured as that type
    return {"tag": tag, "sheet": result.sheet, "type": type_no, "has_type": entry is not None,
            "choices": _type_choices(result),
            "letters": mark.letter_states(shown, letters),
            "drawing": mark.drawing_payload(drawing, analyze_drawing(drawing), sizes)}


@app.post("/api/jobs/{job_id}/mark/{tag}")
def mark_and_confirm(job_id: str, tag: str, body: dict = Body(...)) -> dict:
    """Confirm the tag with its letters as marked (`marks`: letter -> {points: [id, id], axis}) and the tool's
    values for the rest. The first tag of a type marked in this check teaches the type, and the type's other
    held-back tags are measured again; later ones measure themselves only."""
    job, result = _mark_result(job_id, tag)
    if result.status == check.UNIQUE_SKIPPED:
        raise HTTPException(422, "This tag was marked as a unique support: it isn't counted, so there is nothing to confirm")
    type_no, entry = _mark_type(result, body.get("type"))
    marks = body.get("marks") or {}
    drawing = _geometry(result)
    analysis = analyze_drawing(drawing)
    sizes = sizes_of(entry["template"]) if entry else None
    picks, why = mark.picks_from_marks(mark.points_of(drawing, analysis, sizes), marks)
    if why:
        raise HTTPException(422, why)
    values, problem = mark.values_from_picks(analysis, picks, sizes) if picks else ({}, "")
    if picks and not values:
        raise HTTPException(422, problem)
    base = _as_type(result, type_no, entry, drawing)   # confirmed as another type: that type's values, not the tool's
    retyped = base is not result
    merged = {l: (Decimal(str(v)), base.drawn.get(l)) for l, v in base.exact.items() if l not in values}
    merged.update(values)
    letters = entry["dims"] if entry else sorted(merged)
    missing = [l for l in letters if l not in merged]
    if missing:
        raise HTTPException(422, f"Mark {', '.join(missing)} first: the tool has no value for them")
    if not merged:
        raise HTTPException(422, "No side of this drawing is measured, so there is nothing to confirm: mark the sides first")

    taught = False
    rules_from = mark.element_picks(picks)   # corners of other shapes measure this drawing only
    if rules_from and entry and (result.sheet, type_no) not in job.taught:
        dims, _ = teach.rules_from_picks(entry["template"], analysis, rules_from)
        if dims:
            teach.save_rules(result.sheet, type_no, dims)
            job.taught.add((result.sheet, type_no))
            taught = True
    with job.lock:
        if picks or retyped:
            teach.set_values(result, merged, type_no, "Measured by the points marked in the review" if picks
                             else f"Measured as Type {type_no}, the type chosen in the review")
            result.marked = sorted(set(result.marked) | set(picks))
            if retyped:
                result.dwg_type = type_no
        teach.confirm(result)
    again = _measure_type_again(job, result.sheet, type_no, frozenset({tag})) if taught else []
    accept = body.get("accept")
    if accept:
        teach.accept_lookalike(result.sheet, int(accept["type"]), int(accept["other"]))
    if job.support_class != BOTH:
        with job.lock:
            results = [job.results[t] for t in job.order]
        job.sheet_hint = _sheet_hint(job.support_class, results)
    return {"confirmed": tag, "taught": taught, "measured_again": again}


@app.post("/api/jobs/{job_id}/confirm")
def confirm_tags(job_id: str, body: dict = Body(...)) -> dict:
    """The engineer checked these tags' values against the sheet: they go in the report. `accept`: also
    remember that drawings of `type` that fit `other` exactly are `type` (a look-alike group)."""
    job = _done_job(job_id)
    tags = body.get("tags") or []
    with job.lock:
        done = []
        for t in tags:
            r = job.results.get(t)
            if r and r.dims:
                teach.confirm(r)
                done.append(t)
    accept = body.get("accept")
    if accept and done:
        sheet = job.results[done[0]].sheet
        teach.accept_lookalike(sheet, int(accept["type"]), int(accept["other"]))
    if job.support_class != BOTH:
        with job.lock:
            results = [job.results[t] for t in job.order]
        job.sheet_hint = _sheet_hint(job.support_class, results)
    return {"confirmed": done}


@app.post("/api/jobs/{job_id}/confirm-rest")
def confirm_rest(job_id: str, body: dict = Body(...)) -> dict:
    """The engineer accepted the tool's values on enough tags of a group to trust the rest: confirm the remaining
    `tags` as `type`, but only those whose drawing fits that type and has a value for every letter the sheet gives
    it (a tag the tool took for another type is measured afresh as this one); the others stay for a look, each
    with the reason."""
    job = _done_job(job_id)
    type_no = int(body["type"])
    confirmed, skipped = [], {}
    for tag in body.get("tags") or []:
        r = job.results.get(tag)
        if not r or report.in_report(r):
            continue
        entry = _types_for(r.sheet).get(type_no)
        if r.status == check.UNIQUE_SKIPPED or tag in teach.unique_tags():
            skipped[tag] = "a unique support"
            continue
        if not entry:
            skipped[tag] = f"Type {type_no} isn't on the sheet"
            continue
        try:
            base = r if r.dwg_type == type_no else _as_type(r, type_no, entry, _geometry(r))
        except HTTPException as exc:
            skipped[tag] = exc.detail
            continue
        missing = [l for l in entry["dims"] if l not in base.exact]
        if base.dwg_type != type_no:
            skipped[tag] = f"the drawing doesn't fit Type {type_no}"
        elif missing:
            skipped[tag] = f"no value for {', '.join(missing)}"
        else:
            with job.lock:
                if base is not r:
                    teach.set_values(r, {l: (Decimal(str(v)), base.drawn.get(l)) for l, v in base.exact.items()},
                                     type_no, f"Measured as Type {type_no}, the type chosen in the review")
                    r.dwg_type = type_no
                teach.confirm(r, auto=True)
                r.review_group = body.get("group") or ""
            confirmed.append(tag)
    accept = body.get("accept")
    if accept and confirmed:
        teach.accept_lookalike(job.results[confirmed[0]].sheet, int(accept["type"]), int(accept["other"]))
    if job.support_class != BOTH:
        with job.lock:
            results = [job.results[t] for t in job.order]
        job.sheet_hint = _sheet_hint(job.support_class, results)
    return {"confirmed": confirmed, "skipped": skipped}


@app.post("/api/jobs/{job_id}/unique")
def unique_tags(job_id: str, body: dict = Body(...)) -> dict:
    """The engineer says these drawings are unique supports: not measured, not counted, in this check and later
    ones (`undo`: they are typical after all, and are checked again)."""
    job = _done_job(job_id)
    tags = [t for t in body.get("tags") or [] if t in job.results]
    if not tags:
        raise HTTPException(400, "Say which tags")
    undo = bool(body.get("undo"))
    teach.set_unique(tags, not undo)
    listed = read_client_list(job.client_path).by_tag()
    libraries = _job_libraries(job) if undo else {}
    with job.lock:
        for t in tags:
            r = job.results[t]
            if not undo:
                teach.mark_unique(r)
            elif r.status == check.UNIQUE_SKIPPED and r.sha256 and r.client_type != UNIQUE:
                entry = listed.get(t)
                sheet = entry.sheet if entry and entry.sheet else ("" if job.support_class == BOTH else job.support_class)
                fresh = judge_tag(t, r.client_type, sheet, _geometry(r), libraries)
                fresh.sl_no, fresh.deck, fresh.sha256 = r.sl_no, r.deck, r.sha256
                job.results[t] = fresh
    return {"unique": not undo, "tags": tags}


def _job_libraries(job: Job) -> dict[str, dict[int, dict]]:
    sheets = config.CLASSES if job.support_class == BOTH else (job.support_class,)
    return {c: _types_for(c) for c in sheets}


@app.get("/api/taught")
def taught_list() -> dict:
    """What was taught, per sheet and type, so a wrong lesson can be undone."""
    out = {}
    for c in config.CLASSES:
        data = teach.load(c)
        types = sorted({int(t) for t in data["rules"]} | {int(t) for t in data["accept"]})
        out[c] = [{"type": t, "letters": sorted(data["rules"].get(str(t), {})),
                   "lookalikes": data["accept"].get(str(t), [])} for t in types]
    return {"sheets": out, "unique": sorted(teach.unique_tags())}


@app.delete("/api/taught/{support_class}/{type_no}")
def taught_forget(support_class: str, type_no: int) -> dict:
    """Undo what was taught for one type: its letters are measured from the sheet's arrows again."""
    if not teach.forget_type(_check_class(support_class), type_no):
        raise HTTPException(404, "Nothing was taught for this type")
    return {"forgotten": [support_class, type_no]}


def _open_in_cad(path: Path) -> None:
    """Open a DWG the way a double-click would (AutoCAD or TrueView); without a .dwg association, start the
    installed reader's own program."""
    try:
        os.startfile(path)
        return
    except OSError:
        pass
    reader = config.find_reader()
    for name in ("acad.exe", "dwgviewr.exe"):
        exe = reader.exe.parent / name if reader else None
        if exe and exe.is_file():
            subprocess.Popen([str(exe), str(path)])
            return
    raise HTTPException(409, "No program to open DWG files was found. Install AutoCAD or DWG TrueView.")


@app.post("/api/jobs/{job_id}/open/{tag}")
def open_drawing(job_id: str, tag: str) -> dict:
    """Open this tag's drawing (the copy taken for the check) in AutoCAD or TrueView."""
    job = _job(job_id)
    files, _ = plan_batch(job.dwgs, read_client_list(job.client_path))
    path = files.get(tag)
    if not path or not path.is_file():
        raise HTTPException(404, "This drawing is no longer kept. Run the check again to open it.")
    _open_in_cad(path)
    return {"opened": path.name}


@app.get("/api/jobs/{job_id}/download/{kind}")
def download(job_id: str, kind: str, name: str = "", sheet: str = "") -> FileResponse:
    """`sheet`: with a run against both sheets, which sheet's report (each sheet has its own client report)."""
    job = _job(job_id)
    if job.state != "done":
        raise HTTPException(409, "The check has not finished yet")
    results = [job.results[t] for t in job.order]
    base = report.safe_filename(name or job.report_name)
    out = job.folder / "out"
    out.mkdir(exist_ok=True)
    if kind in ("xlsx", "ods"):
        if job.support_class == BOTH:
            if sheet not in config.CLASSES:
                raise HTTPException(400, "Say which report: internal or external")
            results = [r for r in results if r.sheet in (sheet, "")]
        existing = report.read_report(job.existing_report) if job.existing_report else []
        rows = report.merge_rows(existing, results)
        path = out / f"report-{sheet or job.support_class}.{kind}"
        (report.write_xlsx if kind == "xlsx" else report.write_ods)(path, rows, report.qc_rows(results))
        filename = f"{base}.{kind}"
        media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if kind == "xlsx"
                 else "application/vnd.oasis.opendocument.spreadsheet")
    elif kind == "client":
        client = read_client_list(job.client_path)
        path = out / "client.xlsx"
        report.write_client_copy(client, results, path)
        filename = f"{base} - client list checked.xlsx"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        raise HTTPException(404, "Unknown download")
    return FileResponse(path, media_type=media, filename=filename)
