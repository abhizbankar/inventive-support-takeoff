"""Reads the client's support list (Sl.No, Deck, Tag Number, Type, Comments, and optionally Sheet:
Internal or External, which a mixed list needs so no tag's type sheet is guessed)."""
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

UNIQUE = "UNIQUE"
SHEETS = ("internal", "external")


@dataclass
class ClientTag:
    row: int            # worksheet row, so comments can be written back
    sl_no: object
    deck: str
    tag: str
    type: int | str     # int, "UNIQUE", or the raw text if it is neither
    comments: str
    sheet: str = ""     # "internal", "external", or "" when the list doesn't say (or says something else)
    sheet_raw: str = ""


@dataclass
class ClientList:
    path: Path
    sheet: str
    columns: dict[str, int]   # field -> 1-based column
    tags: list[ClientTag]
    headers: dict[str, str] = field(default_factory=dict)   # field -> header text as written
    header_row: int = 1

    def by_tag(self) -> dict[str, ClientTag]:
        return {t.tag: t for t in self.tags}

    @property
    def has_sheet_column(self) -> bool:
        return "sheet" in self.columns

    def without_sheet(self) -> list[ClientTag]:
        """Tags to be checked whose Internal/External value is missing or unreadable (UNIQUE tags aren't checked)."""
        return [t for t in self.tags if t.type != UNIQUE and t.sheet not in SHEETS]


def normalise_sheet(value) -> str:
    """Internal / External in any usual spelling (INT, Ext., I, E); "" for anything else."""
    text = str(value or "").strip().lower().rstrip(".")
    if text in ("i", "int", "internal") or text.startswith("intern"):
        return "internal"
    if text in ("e", "ext", "external") or text.startswith("extern"):
        return "external"
    return ""


def normalise_type(value) -> int | str:
    if value is None:
        return ""
    if isinstance(value, (int, float)) and float(value).is_integer():
        return int(value)
    text = str(value).strip().upper().replace("TYPE", "").replace("-", "").strip()
    if text.isdigit():
        return int(text)
    return UNIQUE if text.startswith("UNIQ") else str(value).strip()


def _field(header: str) -> str | None:
    h = header.strip().lower()
    for ch in ". /-_()":
        h = h.replace(ch, "")
    if h.startswith("sheet") or h in ("class", "supportclass", "internalexternal", "intext", "ie"):
        return "sheet"
    if h.startswith("tag"):
        return "tag"
    if h.startswith("type"):
        return "type"
    if h.startswith("deck"):
        return "deck"
    if h.startswith("comment"):
        return "comments"
    if h in ("slno", "sno", "no", "srno"):
        return "sl_no"
    return None


def read_client_list(path: Path) -> ClientList:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            for header_row, values in enumerate(rows, 1):
                columns, headers = {}, {}
                for col, value in enumerate(values, 1):
                    name = _field(str(value)) if value is not None else None
                    if name and name not in columns:
                        columns[name] = col
                        headers[name] = str(value).strip()
                if "tag" in columns and "type" in columns:
                    break
                if header_row > 20:
                    columns = {}
                    break
            else:
                continue
            if not columns:
                continue
            tags = []
            for r, values in enumerate(rows, header_row + 1):
                get = lambda f: values[columns[f] - 1] if f in columns and columns[f] - 1 < len(values) else None
                tag = get("tag")
                if not tag or not str(tag).strip():
                    continue
                raw_sheet = str(get("sheet") or "").strip()
                tags.append(ClientTag(r, get("sl_no"), str(get("deck") or "").strip(), str(tag).strip(),
                                      normalise_type(get("type")), str(get("comments") or "").strip(),
                                      normalise_sheet(raw_sheet), raw_sheet))
            return ClientList(path, ws.title, columns, tags, headers, header_row)
    finally:
        wb.close()
    raise ValueError("No sheet with 'Tag Number' and 'Type' columns found in the client list")
