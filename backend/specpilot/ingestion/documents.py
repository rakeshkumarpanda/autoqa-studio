"""Document parsing (plan section 7.3.1).

Each parser returns a list of sections. A section is a dict with
``heading``, ``level``, ``text``, ``tables`` and ``ref`` (the source
reference: file name plus page, sheet or line).
"""

from __future__ import annotations

import re
from pathlib import Path

SUPPORTED = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".md": "md", ".markdown": "md", ".txt": "txt", ".json": "json"}


def kind_for(filename: str) -> str | None:
    return SUPPORTED.get(Path(filename).suffix.lower())


def _section(heading: str, level: int, text: str, ref: str, tables: list | None = None) -> dict:
    return {"heading": heading.strip() or "Untitled", "level": level, "text": text.strip(), "tables": tables or [], "ref": ref}


_NUMBERED = re.compile(r"^(\d+(\.\d+)*)[.)]?\s+[A-Z][^\n]{0,120}$")


def _looks_like_heading(line: str) -> int:
    s = line.strip()
    if not s or len(s) > 120:
        return 0
    if _NUMBERED.match(s):
        return s.split()[0].rstrip(".)").count(".") + 1
    if s.isupper() and len(s.split()) <= 10 and any(c.isalpha() for c in s):
        return 1
    return 0


def _split_plain(text: str, ref_prefix: str, start_line: int = 1) -> list[dict]:
    sections: list[dict] = []
    heading, level, buf, line_no = "Introduction", 1, [], start_line
    first = start_line
    for i, line in enumerate(text.splitlines(), start=start_line):
        lvl = _looks_like_heading(line)
        if lvl:
            if any(b.strip() for b in buf):
                sections.append(_section(heading, level, "\n".join(buf), f"{ref_prefix} line {first}"))
            heading, level, buf, first = line.strip(), lvl, [], i
        else:
            buf.append(line)
        line_no = i
    if any(b.strip() for b in buf) or not sections:
        sections.append(_section(heading, level, "\n".join(buf), f"{ref_prefix} line {first}"))
    _ = line_no
    return sections


def parse_markdown(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    sections: list[dict] = []
    heading, level, buf, first = path.stem, 1, [], 1
    tables: list[list[list[str]]] = []
    in_code = False
    for i, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            if any(b.strip() for b in buf) or tables:
                sections.append(_section(heading, level, "\n".join(buf), f"{path.name} line {first}", _md_tables(buf)))
            heading, level, buf, first = m.group(2), len(m.group(1)), [], i
        else:
            buf.append(line)
    if any(b.strip() for b in buf) or not sections:
        sections.append(_section(heading, level, "\n".join(buf), f"{path.name} line {first}", _md_tables(buf)))
    return sections


def _md_tables(lines: list[str]) -> list[list[list[str]]]:
    tables, cur = [], []
    for line in lines:
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            cur.append(cells)
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    return tables


def parse_txt(path: Path) -> list[dict]:
    return _split_plain(path.read_text(encoding="utf-8", errors="replace"), path.name)


def parse_pdf(path: Path) -> list[dict]:
    import pdfplumber

    sections: list[dict] = []
    with pdfplumber.open(str(path)) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            tables = [[[(c or "").strip() for c in row] for row in t] for t in (page.extract_tables() or [])]
            page_sections = _split_plain(text, f"{path.name} page {page_no}")
            for s in page_sections:
                s["ref"] = f"{path.name} page {page_no}"
            if tables and page_sections:
                page_sections[-1]["tables"].extend(tables)
            sections.extend(page_sections)
    if not any(s["text"] for s in sections):
        sections.append(_section(path.stem, 1, "", f"{path.name}", []))
        sections[-1]["needs_ocr"] = True
    return _merge_continued(sections)


def _merge_continued(sections: list[dict]) -> list[dict]:
    """Join sections split across pages that kept the default 'Introduction' heading."""
    out: list[dict] = []
    for s in sections:
        if out and s["heading"] == "Introduction" and out[-1]["heading"] != "Introduction":
            out[-1]["text"] += "\n" + s["text"]
            out[-1]["tables"].extend(s["tables"])
        else:
            out.append(s)
    return out


def parse_docx(path: Path) -> list[dict]:
    import docx

    d = docx.Document(str(path))
    sections: list[dict] = []
    heading, level, buf, para_no, first = path.stem, 1, [], 0, 1
    body = d.element.body
    table_iter = iter(d.tables)
    tables_for_section: list = []
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            para_no += 1
            p = docx.text.paragraph.Paragraph(child, d)
            style = (p.style.name if p.style is not None else "") or ""
            m = re.match(r"Heading (\d)", style)
            if m or style == "Title":
                if any(b.strip() for b in buf) or tables_for_section:
                    sections.append(_section(heading, level, "\n".join(buf), f"{path.name} paragraph {first}", tables_for_section))
                heading, level, buf, first, tables_for_section = p.text, int(m.group(1)) if m else 1, [], para_no, []
            else:
                prefix = "- " if "List" in style else ""
                if p.text.strip():
                    buf.append(prefix + p.text)
        elif tag == "tbl":
            try:
                t = next(table_iter)
            except StopIteration:
                continue
            tables_for_section.append([[c.text.strip() for c in row.cells] for row in t.rows])
    if any(b.strip() for b in buf) or tables_for_section or not sections:
        sections.append(_section(heading, level, "\n".join(buf), f"{path.name} paragraph {first}", tables_for_section))
    return sections


def parse_xlsx(path: Path) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    sections = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            rows.append(["" if v is None else str(v).strip() for v in row])
        if not rows:
            continue
        text = "\n".join(" | ".join(r) for r in rows[:500])
        sections.append(_section(ws.title, 1, text, f"{path.name} sheet {ws.title}", [rows]))
    wb.close()
    return sections


def parse_json(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return [_section(path.stem, 1, text[:200000], path.name)]


PARSERS = {"pdf": parse_pdf, "docx": parse_docx, "xlsx": parse_xlsx, "md": parse_markdown, "txt": parse_txt, "json": parse_json}


def parse_document(path: Path) -> tuple[str, list[dict]]:
    kind = kind_for(path.name)
    if not kind:
        raise ValueError(f"Unsupported file type: {path.suffix}. Use PDF, DOCX, XLSX, MD or TXT.")
    return kind, PARSERS[kind](path)


def sections_to_text(sections: list[dict], with_refs: bool = True) -> str:
    parts = []
    for s in sections:
        head = f"## {s['heading']}" + (f"  [source: {s['ref']}]" if with_refs else "")
        body = s["text"]
        for t in s.get("tables", []):
            body += "\n" + "\n".join(" | ".join(r) for r in t)
        parts.append(f"{head}\n{body}")
    return "\n\n".join(parts)
