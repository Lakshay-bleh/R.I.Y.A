import pytest

from riya.tools.builtin import docs
from riya.tools.builtin.docs import DocError, docs_read, docs_search


def make_pdf(path, text):
    """A minimal valid one-page PDF with a real text layer."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []

    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"

    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
    path.write_bytes(out)


@pytest.fixture
def folder(tmp_path):
    pytest.importorskip("pypdf")
    docx = pytest.importorskip("docx")
    openpyxl = pytest.importorskip("openpyxl")

    make_pdf(tmp_path / "lease.pdf", "The tenant must give ninety days written notice before leaving the apartment")
    make_pdf(tmp_path / "recipe.pdf", "Mix ripe bananas with flour and sugar then bake the bread")

    document = docx.Document()
    document.add_paragraph("We decided to migrate the database to PostgreSQL next quarter.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Owner", "Priya"
    document.save(tmp_path / "notes.docx")

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet.append(["Item", "Cost"])
    sheet.append(["Rent", 1200])
    book.save(tmp_path / "budget.xlsx")

    (tmp_path / "page.html").write_text("<script>alert(1)</script><h1>Title</h1><p>Hello <b>world</b> &amp; all</p>")
    (tmp_path / "data.csv").write_text("name,age\nAda,36\n")
    (tmp_path / "plain.txt").write_text("just text")
    (tmp_path / "bin.pdf").write_bytes(b"%PDF-1.4 garbage")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "secret.txt").write_text("hidden notice about bananas")

    return tmp_path


def read(folder, name, **kw):
    return docs_read(str(folder / name), **kw)["text"]


def test_reads_each_format(folder):
    assert "ninety days" in read(folder, "lease.pdf") and "[page 1]" in read(folder, "lease.pdf")
    assert "PostgreSQL" in read(folder, "notes.docx") and "Owner | Priya" in read(folder, "notes.docx")
    assert read(folder, "budget.xlsx") == "[sheet Budget]\nItem | Cost\nRent | 1200"
    assert read(folder, "page.html") == "Title\nHello world & all"  # script dropped, entities decoded
    assert read(folder, "data.csv") == "name | age\nAda | 36"
    assert read(folder, "plain.txt") == "just text"


def test_errors_are_plain(folder, tmp_path):
    with pytest.raises(DocError, match="Could not read the PDF"):
        docs_read(str(folder / "bin.pdf"))

    with pytest.raises(DocError, match="No such file"):
        docs_read(str(folder / "missing.pdf"))

    (folder / "x.bin").write_bytes(b"\x00\x01\x02")
    (folder / "old.doc").write_bytes(b"x")

    with pytest.raises(DocError, match="binary"):
        docs_read(str(folder / "x.bin"))

    with pytest.raises(DocError, match="docx"):
        docs_read(str(folder / "old.doc"))


def test_long_documents_come_in_pages(folder):
    (folder / "long.txt").write_text("abc " * 1000)
    first = docs_read(str(folder / "long.txt"), max_chars=1000)

    assert first["total_chars"] == 4000 and first["more"] and first["next_start"] == 1000
    last = docs_read(str(folder / "long.txt"), start=3500, max_chars=1000)

    assert not last["more"] and last["next_start"] is None and len(last["text"]) == 500
    assert "untrusted" in first["note"].lower()


def test_search_finds_the_right_file_and_skips_hidden_folders(folder):
    top = lambda q: docs_search(q, str(folder))["results"][0]["path"].rsplit("/", 1)[-1]

    assert top("how much notice does a tenant give") == "lease.pdf"
    assert top("bake bananas") == "recipe.pdf"
    assert top("what database are we moving to") == "notes.docx"
    assert top("rent") == "budget.xlsx"

    paths = [r["path"] for r in docs_search("bananas notice", str(folder), limit=15)["results"]]
    assert not any(".hidden" in p for p in paths)


def test_search_reports_unreadable_files_and_caches(folder, monkeypatch):
    result = docs_search("tenant", str(folder))

    assert any("bin.pdf" in u for u in result["unreadable"])

    calls = []
    real = docs.extract_text
    monkeypatch.setattr(docs, "extract_text", lambda p: calls.append(p) or real(p))
    docs_search("tenant", str(folder))

    assert [c.name for c in calls] == ["bin.pdf"]  # only the unreadable file is retried


def test_search_rejects_bad_input(folder, tmp_path):
    with pytest.raises(DocError, match="not a folder"):
        docs_search("x", str(tmp_path / "nope"))

    with pytest.raises(DocError, match="what to look for"):
        docs_search("  ", str(folder))
