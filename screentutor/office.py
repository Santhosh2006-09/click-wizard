"""Makes and edits Word and Excel files directly, without opening Office."""

import io
import re
import zipfile

from .documents import read_part
from .driver import Refused

MAX_BLOCKS, MAX_CELLS = 1000, 5000
STYLES = {"title": "Title", "heading 1": "Heading 1", "heading 2": "Heading 2", "text": "Normal",
          "bullet": "List Bullet", "number": "List Number"}
CELL = re.compile(r"[A-Z]{1,3}[1-9]\d{0,6}")
NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d{1,14})?")
PERCENT = re.compile(r"-?\d{1,12}(\.\d{1,10})?%")
# Formulas that reach the internet, other programs or other files.
OUTSIDE = re.compile(r"\b(webservice|hyperlink|image|importdata|call|register(\.id)?|exec|rtd|filterxml|stockhistory|"
                     r"py|cube\w*)\s*\(|[|\[]|://|\\\\", re.IGNORECASE)
# Parts of a workbook that would be lost by saving it here.
FRAGILE = re.compile(r"xl/(drawings|charts|pivot|slicer|embeddings|media|activeX|ctrlProps|externalLinks|"
                     r"vbaProject|model|richData|threadedComments|timelines|queryTables|connections)|customXml/item",
                     re.IGNORECASE)


def _open(raw, make, name):
    try:
        return make(io.BytesIO(raw))
    except Exception as error:  # damaged and protected files fail in many ways
        raise Refused(f"{name} is damaged or protected, so it could not be opened.") from error


def _bytes(document) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _plain(text):
    if any(ord(c) < 32 and c not in "\n\t" for c in text):
        raise Refused("The text contains control characters.")
    return text


def _add(document, blocks):
    if len(blocks) > MAX_BLOCKS:
        raise Refused(f"Add at most {MAX_BLOCKS} paragraphs at a time.")
    names = {style.name for style in document.styles}
    for block in blocks:
        style = STYLES[block["style"]]
        document.add_paragraph(_plain(block["text"]), style=style if style in names else None)


def new_word(blocks) -> bytes:
    import docx

    document = docx.Document()
    _add(document, blocks)
    return _bytes(document)


def _paragraphs(part):
    """Every paragraph, including those in tables."""
    yield from part.paragraphs
    for table in part.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from _paragraphs(cell)


def _replace(paragraph, old, new) -> int:
    """Swap text while keeping the formatting it started in."""
    count = start = 0
    while True:
        runs = paragraph.runs
        at = "".join(r.text for r in runs).find(old, start)
        if at < 0:
            return count
        end, place, first = at + len(old), 0, True
        for run in runs:
            text = run.text
            left, right = max(at - place, 0), min(end - place, len(text))
            place += len(text)
            if left < right:
                run.text = text[:left] + (new if first else "") + text[right:]
                first = False
        start, count = at + len(new), count + 1


def edit_word(raw, name, replacements, blocks) -> tuple[bytes, int]:
    import docx

    document = _open(raw, docx.Document, name)
    total = 0
    for change in replacements:
        old, new = change["old"], _plain(change["new"])
        if not old:
            raise Refused("Say which text to replace.")
        seen, count = set(), 0
        for paragraph in _paragraphs(document):
            if paragraph._p not in seen:  # merged table cells appear more than once
                seen.add(paragraph._p)
                count += _replace(paragraph, old, new)
        if not count:
            raise Refused(f'"{old[:80]}" is not in the document, so nothing was changed. '
                          "Text must match exactly and stay within one paragraph.")
        total += count
    _add(document, blocks)
    return _bytes(document), total


def _set(cell, text):
    """Numbers become numbers, but codes such as 007 or a long card or phone number stay as text."""
    text = _plain(text)
    if text.startswith("=") and len(text) > 1:
        if OUTSIDE.search(text):
            raise Refused("Formulas may not reach the internet, other programs or other files.")
        cell.value = text
    elif NUMBER.fullmatch(text):
        cell.value = float(text) if "." in text else int(text)
    elif PERCENT.fullmatch(text):
        cell.value = float(text[:-1]) / 100
        cell.number_format = "0.00%" if "." in text else "0%"
    else:
        cell.value = text or None
        if text:
            cell.data_type = "s"  # never treated as a formula


def edit_excel(raw, name, sheet, cells) -> bytes:
    """Change cells, or make a new workbook when `raw` is empty."""
    import openpyxl
    from openpyxl.styles import Font

    if not 1 <= len(cells) <= MAX_CELLS:
        raise Refused(f"Change 1 to {MAX_CELLS} cells at a time.")
    if raw:
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as parts:
                # Newer kinds of formatting are kept in an extension list, which would be dropped.
                fragile = any(FRAGILE.match(part) or part.startswith("xl/worksheets/sheet")
                              and b"<extLst" in read_part(parts, part) for part in parts.namelist())
        except zipfile.BadZipFile:
            raise Refused(f"{name} is damaged or protected, so it could not be opened.") from None
        if fragile:
            raise Refused(f"{name} has charts, pictures or other parts that could be lost. Change it in Excel instead.")
        book = _open(raw, openpyxl.load_workbook, name)
        if sheet and sheet not in book.sheetnames:
            _new_sheet(book.create_sheet, sheet)
        page = book[sheet] if sheet else book.active
    else:
        book = openpyxl.Workbook()
        page = book.active
        if sheet:
            _new_sheet(lambda title: setattr(page, "title", title), sheet)
    for change in cells:
        place = change["cell"].upper().replace("$", "")
        if not CELL.fullmatch(place) or not _exists(place):
            raise Refused(f"{change['cell']} is not a cell. Use names such as B2.")
        try:
            _set(page[place], change["value"])
            if change["bold"]:
                page[place].font = Font(name=page[place].font.name, size=page[place].font.size, bold=True)
        except (ValueError, AttributeError) as error:
            raise Refused(f"{place} cannot be changed. It may be part of a merged cell.") from error
    return _bytes(book)


def _exists(place) -> bool:
    from openpyxl.utils.cell import coordinate_from_string

    column, row = coordinate_from_string(place)
    return row <= 1_048_576 and (len(column) < 3 or column <= "XFD")


def _new_sheet(make, title):
    if len(title) > 31 or re.search(r"[\\/*?:\[\]]", title):
        raise Refused(f"{title} is not a valid sheet name.")
    make(title)
