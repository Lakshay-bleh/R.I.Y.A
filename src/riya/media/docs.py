"""Documents: read and summarise PDF, Word, Excel, PowerPoint, text and code; tables from spreadsheets; make a doc or sheet from words."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from riya.media.base import MediaError, free_name, human, note, pick, resolve

CODE = {".py", ".js", ".ts", ".c", ".cpp", ".java", ".go", ".rs", ".sh", ".html", ".css", ".json", ".yaml", ".yml", ".toml", ".sql", ".rb", ".php"}


class Docs:
    # ------------------------------------------------------------------ reading

    def text(self, path, max_chars: int = 20000) -> str:
        p = path if isinstance(path, Path) else pick(path)
        ext = p.suffix.lower()

        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(p))
            out = []

            for page in reader.pages:
                out.append(page.extract_text() or "")

                if sum(map(len, out)) > max_chars:
                    break

            return "\n".join(out)[:max_chars]

        if ext == ".docx":
            import docx

            document = docx.Document(str(p))
            lines = [para.text for para in document.paragraphs if para.text.strip()]

            for table in document.tables:
                for row in table.rows:
                    lines.append(" | ".join(cell.text.strip() for cell in row.cells))

            return "\n".join(lines)[:max_chars]

        if ext in (".xlsx", ".xlsm"):
            return "\n".join(f"[{name}]\n" + "\n".join(" | ".join(str(c) for c in row) for row in rows[:200]) for name, rows in self._sheets(p).items())[:max_chars]

        if ext == ".pptx":
            from pptx import Presentation

            lines = []

            for number, slide in enumerate(Presentation(str(p)).slides, 1):
                lines.append(f"[Slide {number}]")

                for shape in slide.shapes:
                    if shape.has_text_frame and shape.text_frame.text.strip():
                        lines.append(shape.text_frame.text.strip())

            return "\n".join(lines)[:max_chars]

        raw = p.read_bytes()[: max_chars * 4]

        if b"\x00" in raw[:2048]:
            raise MediaError(f"I can't read {p.name} as text.")

        return raw.decode("utf-8", errors="replace")[:max_chars]

    def read(self, path: str, max_chars: int = 12000) -> dict:
        p = pick(path)
        text = self.text(p, max_chars)
        note(p)
        extra = {}

        if p.suffix.lower() == ".pdf":
            from pypdf import PdfReader

            extra["pages"] = len(PdfReader(str(p)).pages)

        return {"path": str(p), "text": text, "truncated": len(text) >= max_chars, **extra}

    def summary(self, path: str, sentences: int = 5) -> dict:
        """A quick outline without a model: kind, size, headings, the opening lines. The agent writes the real summary from `read`."""

        p = pick(path)
        text = self.text(p, 30000)
        note(p)
        words = len(text.split())
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        headings = [ln for ln in lines if (ln.startswith("#") or (len(ln) < 60 and ln.istitle() and not ln.endswith("."))) ][:8]
        flat = re.sub(r"\s+", " ", text)
        sents = re.split(r"(?<=[.!?])\s+", flat)
        head = " ".join(sents[:sentences])[:700]
        kind = {".pdf": "PDF", ".docx": "Word document", ".xlsx": "spreadsheet", ".pptx": "presentation"}.get(p.suffix.lower(), "code file" if p.suffix.lower() in CODE else "text file")
        pages = ""

        if p.suffix.lower() == ".pdf":
            from pypdf import PdfReader

            pages = f", {len(PdfReader(str(p)).pages)} pages"

        return {"path": str(p), "words": words, "headings": headings, "opening": head,
                "summary": f"{p.name} is a {kind} ({human(p.stat().st_size)}{pages}, about {words} words). It starts: {head}" if head else f"{p.name} is a {kind} with no readable text."}

    # ------------------------------------------------------------------ tables

    def _sheets(self, p: Path) -> dict:
        if p.suffix.lower() == ".csv":
            with open(p, newline="", encoding="utf-8", errors="replace") as handle:
                return {"csv": [row for row in csv.reader(handle)]}

        from openpyxl import load_workbook

        book = load_workbook(str(p), read_only=True, data_only=True)

        try:
            return {ws.title: [["" if c is None else c for c in row] for row in ws.iter_rows(values_only=True)] for ws in book.worksheets}

        finally:
            book.close()

    def tables(self, path: str, sheet: str = "", max_rows: int = 50) -> dict:
        p = pick(path)
        note(p)

        if p.suffix.lower() == ".docx":
            import docx

            tables = [[[cell.text.strip() for cell in row.cells] for row in t.rows] for t in docx.Document(str(p)).tables]

            return {"path": str(p), "tables": [{"name": f"table {i + 1}", "rows": t[:max_rows], "row_count": len(t)} for i, t in enumerate(tables)],
                    "summary": f"{len(tables)} table(s) in {p.name}."}

        sheets = self._sheets(p)

        if sheet:
            sheets = {k: v for k, v in sheets.items() if sheet.lower() in k.lower()}

        tables = [{"name": name, "header": rows[0] if rows else [], "rows": rows[1:max_rows + 1], "row_count": max(len(rows) - 1, 0)} for name, rows in sheets.items()]
        head = ", ".join(f"{t['name']} ({t['row_count']} rows: {', '.join(map(str, t['header'][:5]))})" for t in tables)

        return {"path": str(p), "tables": tables, "summary": f"{p.name}: {head}." if tables else f"No table in {p.name}."}

    # ------------------------------------------------------------------ creating

    def create(self, path: str, content: str = "", title: str = "", rows=None) -> dict:
        """Make a document from a description: .docx (lines; '# ' makes headings), .xlsx/.csv (rows, or lines split on commas/tabs/|),
        .pptx (slides separated by a line of ---, first line a title), .pdf or .txt/.md (text)."""

        target = free_name(resolve(path))
        ext = target.suffix.lower() or ".txt"

        if not target.suffix:
            target = target.with_suffix(".txt")

        target.parent.mkdir(parents=True, exist_ok=True)

        if ext == ".docx":
            import docx

            document = docx.Document()

            if title:
                document.add_heading(title, 0)

            for line in content.splitlines():
                if line.startswith("### "):
                    document.add_heading(line[4:], 3)

                elif line.startswith("## "):
                    document.add_heading(line[3:], 2)

                elif line.startswith("# "):
                    document.add_heading(line[2:], 1)

                elif line.startswith(("- ", "* ")):
                    document.add_paragraph(line[2:], style="List Bullet")

                elif line.strip():
                    document.add_paragraph(line)

            document.save(str(target))

        elif ext in (".xlsx", ".csv"):
            table = rows or [re.split(r"\t|\s*\|\s*|,", ln.strip()) for ln in content.splitlines() if ln.strip()]

            if ext == ".csv":
                with open(target, "w", newline="", encoding="utf-8") as handle:
                    csv.writer(handle).writerows(table)

            else:
                from openpyxl import Workbook

                book = Workbook()
                sheet = book.active
                sheet.title = (title or "Sheet1")[:30]

                for row in table:
                    sheet.append([self._number(c) for c in row])

                book.save(str(target))

        elif ext == ".pptx":
            from pptx import Presentation

            deck = Presentation()
            slides = [s.strip() for s in re.split(r"\n-{3,}\n", content) if s.strip()] or [title or "Untitled"]

            for block in slides:
                lines = [ln for ln in block.splitlines() if ln.strip()]
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                slide.shapes.title.text = lines[0].lstrip("# ")
                slide.placeholders[1].text_frame.text = "\n".join(ln.lstrip("-* ") for ln in lines[1:])

            deck.save(str(target))

        elif ext == ".pdf":
            self._pdf(target, (title + "\n\n" if title else "") + content)

        else:
            target.write_text((title + "\n\n" if title else "") + content, encoding="utf-8")

        note(target)

        return {"path": str(target), "size": human(target.stat().st_size), "message": f"Created {target.name}."}

    @staticmethod
    def _number(cell):
        text = str(cell).strip()

        try:
            return int(text)

        except ValueError:
            try:
                return float(text)

            except ValueError:
                return text

    @staticmethod
    def _pdf(target: Path, text: str) -> None:
        """A plain text PDF (Helvetica, A4) written by hand so the text stays selectable and readable."""

        wrapped = []

        for line in text.splitlines() or [""]:
            line = line.encode("latin-1", "replace").decode("latin-1")

            while len(line) > 90:
                cut = line.rfind(" ", 0, 90)
                cut = cut if cut > 0 else 90
                wrapped.append(line[:cut])
                line = line[cut:].lstrip()

            wrapped.append(line)

        per_page = 52
        pages = [wrapped[i:i + per_page] for i in range(0, len(wrapped), per_page)] or [[""]]
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
        kids = []

        for batch in pages:
            body = "BT /F1 11 Tf 14 TL 50 800 Td\n" + "\n".join("(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for ln in batch) + "\nET"
            stream = body.encode("latin-1")
            objects.append(b"<< /Length %d >> stream\n" % len(stream) + stream + b"\nendstream")
            content_id = len(objects)
            objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode())
            kids.append(len(objects))

        objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
        out = bytearray(b"%PDF-1.4\n")
        offsets = []

        for number, obj in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + obj.replace(b"stream\n", b"stream\n", 1) + b"\nendobj\n"

        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()

        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode()

        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        target.write_bytes(bytes(out))
