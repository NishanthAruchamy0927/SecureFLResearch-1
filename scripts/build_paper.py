"""Build the research paper DOCX, HTML and PDF from FINAL_RESEARCH_PAPER.md.

Supports the Markdown subset the paper uses: headings, paragraphs, bullet and
numbered lists, pipe tables, images, display equations ($$...$$, rendered with
matplotlib mathtext), **bold**, *italic*, `code`, ~subscript~ and \\* escapes.

Requirements (kept out of the frozen experiment environment):
    pip install python-docx==1.1.2 matplotlib
PDF output additionally needs Microsoft Edge or Chrome (headless print-to-pdf).

Usage:
    python scripts/build_paper.py [--no-pdf]
Outputs: paper/SecureFLResearch_Research_Paper.{docx,html,pdf} and paper/equations/*.png
"""
from __future__ import annotations

import argparse
import base64
import html
import re
import shutil
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "FINAL_RESEARCH_PAPER.md"
OUT = ROOT / "paper"
STEM = "SecureFLResearch_Research_Paper"
INLINE = re.compile(r"(\*\*.+?\*\*|\\\*|\*[^*\s][^*]*?\*|`[^`]+`|~[^~\s]+~)")
IMAGE = re.compile(r"^!\[(.*)\]\((.+)\)\s*$")


# ----------------------------------------------------------------------------- parsing
def parse(text: str) -> list[tuple]:
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        end = lines.index("---", 1)
        lines = lines[end + 1:]
    blocks: list[tuple] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            blocks.append(("h", level, line[level:].strip()))
        elif line.startswith("$$"):
            blocks.append(("math", line.strip().strip("$").strip()))
        elif IMAGE.match(line):
            caption, path = IMAGE.match(line).groups()
            blocks.append(("img", caption, path))
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows))
            continue
        elif re.match(r"^(- |\d+\. )", line):
            ordered = bool(re.match(r"^\d+\. ", line))
            items = []
            while i < len(lines) and re.match(r"^(- |\d+\. )", lines[i]):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i]).strip())
                i += 1
            blocks.append(("list", ordered, items))
            continue
        else:
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||- |\d+\. |\$\$|!\[)", lines[i]):
                para.append(lines[i].strip())
                i += 1
            blocks.append(("p", " ".join(para)))
            continue
        i += 1
    return blocks


def tokens(text: str) -> list[tuple[str, str]]:
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part == "\\*":
            out.append(("text", "*"))
        elif part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append(("bold", part[2:-2]))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append(("italic", part[1:-1]))
        elif part.startswith("`"):
            out.append(("code", part[1:-1]))
        elif part.startswith("~") and part.endswith("~") and len(part) > 2:
            out.append(("sub", part[1:-1]))
        else:
            out.append(("text", part))
    return out


# ----------------------------------------------------------------------------- equations
def render_equations(blocks: list[tuple]) -> dict[str, Path]:
    eq_dir = OUT / "equations"
    eq_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for index, block in enumerate(b for b in blocks if b[0] == "math"):
        path = eq_dir / f"equation_{index + 1}.png"
        fig = plt.figure()
        fig.text(0, 0, f"${block[1]}$", fontsize=15)
        fig.savefig(path, dpi=220, bbox_inches="tight", pad_inches=0.06, facecolor="white")
        plt.close(fig)
        paths[block[1]] = path
    return paths


# ----------------------------------------------------------------------------- DOCX
def add_runs(paragraph, text: str, size: float | None = None) -> None:
    for kind, value in tokens(text):
        run = paragraph.add_run(value)
        run.bold = kind == "bold"
        run.italic = kind == "italic"
        run.font.subscript = kind == "sub"
        if kind == "code":
            run.font.name = "Consolas"
            run.font.size = Pt(9)
        elif size:
            run.font.size = Pt(size)


def shade(cell, color: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), color)
    props.append(shading)


def build_docx(blocks: list[tuple], equations: dict[str, Path]) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Cm(2.2)
    section.top_margin = section.bottom_margin = Cm(2.0)
    styles = doc.styles
    styles["Normal"].font.name = "Cambria"
    styles["Normal"].font.size = Pt(10.5)
    for name, size in (("Title", 18), ("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 11)):
        styles[name].font.name = "Calibri"
        styles[name].font.size = Pt(size)
        styles[name].font.color.rgb = RGBColor(0x1F, 0x2A, 0x44)
    figure = 0
    for block in blocks:
        kind = block[0]
        if kind == "h":
            level, text = block[1], block[2]
            if level == 1:
                p = doc.add_paragraph(style="Title")
                add_runs(p, text)
            else:
                p = doc.add_heading(level=min(level - 1, 3))
                add_runs(p, text)
        elif kind == "p":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            add_runs(p, block[1])
        elif kind == "list":
            style = "List Number" if block[1] else "List Bullet"
            for item in block[2]:
                p = doc.add_paragraph(style=style)
                add_runs(p, item)
        elif kind == "math":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(str(equations[block[1]]), height=Cm(1.05))
        elif kind == "img":
            figure += 1
            path = ROOT / block[2]
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(str(path), width=Cm(15.5))
            cap = doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(cap, block[1], size=9)
            for run in cap.runs:
                run.italic = True
        elif kind == "table":
            rows = block[1]
            table = doc.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    cell = table.cell(r, c)
                    cell.text = ""
                    add_runs(cell.paragraphs[0], value, size=8.5)
                    if r == 0:
                        shade(cell, "E8EDF5")
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph()
    path = OUT / f"{STEM}.docx"
    doc.save(path)
    return path


# ----------------------------------------------------------------------------- HTML / PDF
def inline_html(text: str) -> str:
    parts = []
    for kind, value in tokens(text):
        value = html.escape(value)
        parts.append({"bold": f"<strong>{value}</strong>", "italic": f"<em>{value}</em>",
                      "code": f"<code>{value}</code>", "sub": f"<sub>{value}</sub>"}.get(kind, value))
    return "".join(parts)


def data_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


CSS = """
@page { size: A4; margin: 20mm 18mm 20mm 18mm; }
body { font-family: Cambria, Georgia, 'Times New Roman', serif; font-size: 10.5pt; line-height: 1.45;
       color: #1b2233; background: #fff; max-width: 175mm; margin: 0 auto; }
h1 { font-family: Calibri, 'Segoe UI', sans-serif; font-size: 18pt; line-height: 1.25; color: #1f2a44; margin: 0 0 6pt; }
h2 { font-family: Calibri, 'Segoe UI', sans-serif; font-size: 13pt; color: #1f2a44; margin: 16pt 0 5pt;
     border-bottom: 1px solid #c9d3e3; padding-bottom: 2pt; break-after: avoid; }
h3 { font-family: Calibri, 'Segoe UI', sans-serif; font-size: 11pt; color: #1f2a44; margin: 11pt 0 4pt; break-after: avoid; }
p { margin: 0 0 6pt; text-align: justify; hyphens: auto; }
ul, ol { margin: 0 0 6pt 16pt; padding: 0; } li { margin-bottom: 2pt; }
code { font-family: Consolas, monospace; font-size: 8.8pt; background: #f1f4f9; padding: 0 2px; border-radius: 2px; }
table { border-collapse: collapse; margin: 6pt auto 10pt; font-size: 8.6pt; break-inside: avoid; }
th, td { border: 1px solid #b9c4d6; padding: 2.5pt 5pt; text-align: left; vertical-align: top; }
th { background: #e8edf5; }
figure { margin: 8pt 0 10pt; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; }
figcaption { font-size: 8.8pt; font-style: italic; color: #3a455c; margin-top: 3pt; text-align: left; }
.eq { text-align: center; margin: 6pt 0 8pt; } .eq img { height: 30pt; }
"""


def build_html(blocks: list[tuple], equations: dict[str, Path]) -> Path:
    body = []
    for block in blocks:
        kind = block[0]
        if kind == "h":
            body.append(f"<h{block[1]}>{inline_html(block[2])}</h{block[1]}>")
        elif kind == "p":
            body.append(f"<p>{inline_html(block[1])}</p>")
        elif kind == "list":
            tag = "ol" if block[1] else "ul"
            body.append(f"<{tag}>" + "".join(f"<li>{inline_html(i)}</li>" for i in block[2]) + f"</{tag}>")
        elif kind == "math":
            body.append(f'<div class="eq"><img alt="{html.escape(block[1])}" src="{data_uri(equations[block[1]])}"></div>')
        elif kind == "img":
            body.append(f'<figure><img alt="" src="{data_uri(ROOT / block[2])}"><figcaption>{inline_html(block[1])}</figcaption></figure>')
        elif kind == "table":
            rows = block[1]
            head = "".join(f"<th>{inline_html(c)}</th>" for c in rows[0])
            rest = "".join("<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
            body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rest}</tbody></table>")
    page = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<title>SecureFLResearch research paper</title>"
            f"<style>{CSS}</style></head><body>{''.join(body)}</body></html>")
    path = OUT / f"{STEM}.html"
    path.write_text(page, encoding="utf-8")
    return path


def find_browser() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return next((c for c in candidates if Path(c).exists()), None)


def build_pdf(html_path: Path) -> Path | None:
    browser = find_browser()
    if browser is None:
        print("No Edge/Chrome found; PDF not built.", file=sys.stderr)
        return None
    pdf = OUT / f"{STEM}.pdf"
    subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html_path.resolve().as_uri()],
                   check=True, timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return pdf


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    blocks = parse(SOURCE.read_text(encoding="utf-8"))
    for block in blocks:
        if block[0] == "img" and not (ROOT / block[2]).is_file():
            raise SystemExit(f"Missing figure: {block[2]}")
    equations = render_equations(blocks)
    print(build_docx(blocks, equations).relative_to(ROOT))
    html_path = build_html(blocks, equations)
    print(html_path.relative_to(ROOT))
    if not args.no_pdf:
        pdf = build_pdf(html_path)
        if pdf:
            print(pdf.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
