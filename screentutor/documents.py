"""Pulls the text out of PDF, Word, Excel and PowerPoint files."""

import re
import zipfile
from xml.etree import ElementTree

from .driver import Refused

MAX_PART = 50_000_000  # bytes of one part once unpacked, so a tiny file cannot fill the memory
MAX_TEXT = 2_000_000
KINDS = {".pdf", ".docx", ".xlsx", ".pptx"}


def read_document(path) -> str:
    try:
        if path.suffix.lower() == ".pdf":
            return _pdf(path)
        with zipfile.ZipFile(path) as book:
            text = {".docx": _word, ".xlsx": _excel, ".pptx": _slides}[path.suffix.lower()](book)
        return text[:MAX_TEXT]
    except Refused:
        raise
    except Exception as error:  # damaged files fail in many different ways
        raise Refused(f"{path.name} is damaged or protected, so it could not be read.") from error


def _pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise Refused(f"{path.name} needs a password. Open it yourself.")
    pages, size = [], 0
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        pages.append(f"[Page {number}]\n{text}")
        size += len(text)
        if size > MAX_TEXT:
            break
    if not size:
        raise Refused(f"{path.name} has no text. It may be a scan, so open it on screen instead.")
    return "\n\n".join(pages)


def read_part(book, name) -> bytes:
    if book.getinfo(name).file_size > MAX_PART:
        raise Refused("That file is too large to read.")
    return book.read(name)


def _part(book, name):
    raw = read_part(book, name)
    if b"<!DOCTYPE" in raw[:2000]:
        raise Refused("That file is not a normal Office file.")
    return ElementTree.fromstring(raw)


def _local(element):
    return element.tag.rsplit("}", 1)[-1]


def _lines(root):
    """Text by paragraph, which Word and PowerPoint both call p."""
    for paragraph in root.iter():
        if _local(paragraph) == "p":
            parts = {"t": lambda e: e.text or "", "tab": lambda _e: "\t", "br": lambda _e: "\n"}
            yield "".join(parts[_local(e)](e) for e in paragraph.iter() if _local(e) in parts)


def _word(book):
    return "\n".join(_lines(_part(book, "word/document.xml")))


def _numbered(book, pattern):
    found = [(int(m[1]), m[0]) for m in map(re.compile(pattern).fullmatch, book.namelist()) if m]
    return sorted(found)


def _slides(book):
    return "\n\n".join(f"[Slide {number}]\n" + "\n".join(filter(None, _lines(_part(book, name))))
                       for number, name in _numbered(book, r"ppt/slides/slide(\d+)\.xml"))


def _excel(book):
    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        shared = ["".join(t.text or "" for t in item.iter() if _local(t) == "t")
                  for item in _part(book, "xl/sharedStrings.xml")]
    links = {r.get("Id"): r.get("Target") for r in _part(book, "xl/_rels/workbook.xml.rels")}
    sheets = []
    for sheet in _part(book, "xl/workbook.xml").iter():
        if _local(sheet) != "sheet":
            continue
        link = next(v for k, v in sheet.attrib.items() if k.endswith("}id"))
        target = links[link].lstrip("/")
        rows = [f"[Sheet {sheet.get('name')}]"]
        for row in _part(book, target if target.startswith("xl/") else f"xl/{target}").iter():
            if _local(row) != "row":
                continue
            cells = [f"{cell.get('r')}={value}" for cell in row if (value := _cell(cell, shared))]
            if cells:
                rows.append(" | ".join(cells))
        sheets.append("\n".join(rows))
    return "\n\n".join(sheets)


def _cell(cell, shared):
    texts = {_local(e): e.text or "" for e in cell.iter()}
    if cell.get("t") == "s" and "v" in texts:
        return shared[int(texts["v"])]
    # A formula has no result until Excel has worked it out.
    return texts.get("t") or texts.get("v") or (f"={texts['f']}" if texts.get("f") else "")
