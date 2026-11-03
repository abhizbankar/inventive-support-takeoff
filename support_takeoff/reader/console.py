"""Runs accoreconsole.exe with a LIST script and returns the text it prints.

DWG TrueView's console has AutoLISP, DXFOUT and SAVEAS disabled, but LIST works and prints every
entity's geometry. The DWG is copied to a temp folder first so the original is never opened for write.
"""
import hashlib
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import config

# No QUIT at the end: after LIST, QUIT left the console hanging. Without it the console exits by itself.
# Every line break is an Enter keypress, so the file must be written with exactly one CRLF per line.
LIST_SCRIPT = "_.LIST\n_ALL\n\n"

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
CREATE_NO_WINDOW = 0x08000000


class ReadError(RuntimeError):
    pass


@dataclass
class ReadResult:
    path: Path
    sha256: str
    text: str | None = None
    error: str | None = None
    cached: bool = False


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode_console(raw: bytes) -> str:
    """The console writes UTF-16-like output; dropping NUL bytes leaves readable text."""
    return raw.replace(b"\x00", b"").decode("utf-8", errors="replace").replace("\r\n", "\n")


def list_dwg(dwg: Path, accore: Path, timeout: int = config.CONSOLE_TIMEOUT_S) -> str:
    with tempfile.TemporaryDirectory(prefix="sc_", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        copy = work / "in.dwg"
        shutil.copyfile(dwg, copy)
        script = work / "list.scr"
        script.write_text(LIST_SCRIPT, encoding="ascii", newline="\r\n")
        try:
            proc = subprocess.run(
                [str(accore), "/i", str(copy), "/s", str(script), "/l", "en-US"],
                cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=timeout, creationflags=BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as exc:
            raise ReadError(f"console timed out after {timeout} s") from exc
    text = decode_console(proc.stdout)
    if " found" not in text:
        tail = " ".join(text.split()[-25:])
        raise ReadError(f"console did not list the drawing: {tail}")
    return text


def read_one(dwg: Path, accore: Path | None, use_cache: bool = True) -> ReadResult:
    sha = file_sha256(dwg)
    cache_file = config.CACHE_DIR / f"{sha}.txt"
    if use_cache and cache_file.is_file():
        return ReadResult(dwg, sha, text=cache_file.read_text(encoding="utf-8"), cached=True)
    if accore is None:
        return ReadResult(dwg, sha, error="accoreconsole.exe not found (install DWG TrueView or AutoCAD)")
    try:
        text = list_dwg(dwg, accore)
    except (ReadError, OSError) as exc:
        return ReadResult(dwg, sha, error=str(exc))
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(text, encoding="utf-8")
    return ReadResult(dwg, sha, text=text)


def read_many(dwgs: list[Path], accore: Path | None, pool: int = config.POOL_SIZE,
              on_result: Callable[[ReadResult], None] | None = None) -> list[ReadResult]:
    """Read DWGs with at most `pool` consoles running at once; cached files return immediately."""
    results = []
    with ThreadPoolExecutor(max_workers=max(1, pool)) as executor:
        futures = [executor.submit(read_one, dwg, accore) for dwg in dwgs]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if on_result:
                on_result(result)
    return results
