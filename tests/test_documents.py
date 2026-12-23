import zipfile

import pytest

from screentutor import files
from screentutor.documents import read_document
from screentutor.driver import Refused
from screentutor.files import Files

W = 'xmlns:w="http://w"'
R = 'xmlns:r="http://r"'


def office(path, **parts):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as book:
        for name, text in parts.items():
            book.writestr(name.replace("__", "/").replace("_DOT_", "."), text)
    return path


def make_pdf(path, *pages):
    """A small real PDF, one line a page."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>",
               f"<</Type/Pages/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}]/Count {len(pages)}>>",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET"
        objects += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents {5 + 2 * i} 0 R"
                    "/Resources<</Font<</F1 3 0 R>>>>>>", f"<</Length {len(stream)}>>stream\n{stream}\nendstream"]
    out, places = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += f"{number} 0 obj{body}endobj\n"
    table = "".join(f"{p:010} 00000 n \n" for p in places)
    out += (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer<</Size {len(objects) + 1}/Root 1 0 R>>"
            f"\nstartxref\n{len(out)}\n%%EOF")
    path.write_bytes(out.encode("latin-1"))
    return path


def test_pdf(tmp_path):
    text = read_document(make_pdf(tmp_path / "a.pdf", "Cells divide", "Mitosis has stages"))
    assert "[Page 2]\nMitosis has stages" in text


def test_word(tmp_path):
    body = f"<w:document {W}><w:p><w:r><w:t>Hello </w:t><w:t>there</w:t></w:r></w:p><w:p><w:t>Two</w:t></w:p></w:document>"
    assert read_document(office(tmp_path / "a.docx", word__document_DOT_xml=body)) == "Hello there\nTwo"


def test_excel(tmp_path):
    book = office(
        tmp_path / "a.xlsx",
        xl__workbook_DOT_xml=f'<workbook {R}><sheets><sheet name="Sales" r:id="rId1"/></sheets></workbook>',
        xl___rels__workbook_DOT_xml_DOT_rels='<R><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></R>',
        xl__sharedStrings_DOT_xml="<sst><si><t>South</t></si></sst>",
        xl__worksheets__sheet1_DOT_xml='<worksheet><row><c r="A1" t="s"><v>0</v></c><c r="B1"><f>1+1</f><v>435</v></c>'
                                       '<c r="C1"/></row></worksheet>')
    assert read_document(book) == "[Sheet Sales]\nA1=South | B1=435"


def test_slides_stay_in_order(tmp_path):
    slides = {f"ppt__slides__slide{n}_DOT_xml": f"<s><p><t>Slide text {n}</t></p></s>" for n in (10, 2, 1)}
    text = read_document(office(tmp_path / "a.pptx", **slides))
    assert [line for line in text.splitlines() if line.startswith("[")] == ["[Slide 1]", "[Slide 2]", "[Slide 10]"]


def test_bad_files_are_explained(tmp_path):
    for name, raw in (("a.pdf", b"junk"), ("a.docx", b"junk"), ("b.xlsx", b"PK\3\4junk")):
        (tmp_path / name).write_bytes(raw)
        with pytest.raises(Refused, match="damaged"):
            read_document(tmp_path / name)
    trick = '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    with pytest.raises(Refused):
        read_document(office(tmp_path / "c.docx", word__document_DOT_xml=trick))


def test_search(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "check_folder", lambda p: p.resolve())
    make_pdf(tmp_path / "bio.pdf", "Cells", "Mitosis has stages")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "mitosis notes.txt").write_text("four parts")
    (tmp_path / "passwords.txt").write_text("mitosis")
    work = Files(None)
    work.choose(tmp_path)
    found = work.search_files("MITOSIS", "")
    assert "bio.pdf [Page 2]: ..." in found and "Mitosis has stages..." in found
    assert "sub\\mitosis notes.txt: in the name" in found and "passwords" not in found
    assert "Nothing found" in work.search_files("zebra", "")
