# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "typer",
#   "rich",
#   "markdown-pdf",
#   "python-docx",
#   "mistune",
# ]
# ///

"""
Convert a Markdown file to PDF, DOCX, and/or HTML — no Pandoc required.

Engines:
  PDF  — markdown-pdf (PyMuPDF), optional custom CSS via --css
  DOCX — mistune (HTML renderer) + python-docx via stdlib HTMLParser
  HTML — mistune + embedded CSS (default stylesheet or --css override)

Usage:
    uv run tools/md_converter.py report.md                       # → report.pdf + report.docx
    uv run tools/md_converter.py report.md --format pdf          # PDF only
    uv run tools/md_converter.py report.md --format docx         # DOCX only
    uv run tools/md_converter.py report.md --format html         # HTML only
    uv run tools/md_converter.py report.md --format all          # all three formats
    uv run tools/md_converter.py report.md --css brand.css       # custom CSS (PDF + HTML)
    uv run tools/md_converter.py report.md --out ~/docs/report   # custom output stem
    uv run tools/md_converter.py report.md --json                # JSON result summary
"""

from __future__ import annotations

import json as _json
from enum import Enum
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console

# Ensure UTF-8 output so Rich glyphs (→ ✓ ✗) don't crash on Windows consoles
# (cp1252) when stdout/stderr is piped or redirected.
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

app = typer.Typer(
    name="md-converter",
    help="Convert Markdown to PDF, DOCX, and/or HTML without Pandoc.",
    no_args_is_help=True,
)
console = Console()


class Format(str, Enum):
    pdf = "pdf"
    docx = "docx"
    html = "html"
    both = "both"        # pdf + docx  (default, backward-compatible)
    all_fmt = "all"      # pdf + docx + html


# ---------------------------------------------------------------------------
# DOCX builder — walks mistune's HTML output via stdlib HTMLParser
# ---------------------------------------------------------------------------

class _DocxBuilder(HTMLParser):
    """Translates HTML (from mistune) into a python-docx Document."""

    def __init__(self, doc):
        super().__init__(convert_charrefs=True)
        self.doc = doc
        self._para = None
        self._run = None
        self._bold = False
        self._italic = False
        self._code = False
        self._in_pre = False
        self._in_li = False
        self._pre_buf: list[str] = []
        self._list_style: Optional[str] = None

    def _new_run(self):
        if self._para is None:
            return
        from docx.shared import Pt
        self._run = self._para.add_run("")
        self._run.bold = self._bold
        self._run.italic = self._italic
        if self._code:
            self._run.font.name = "Courier New"
            self._run.font.size = Pt(9)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._para = self.doc.add_heading("", level=int(tag[1]))
            self._new_run()
        elif tag == "p" and not self._in_li:
            self._para = self.doc.add_paragraph()
            self._new_run()
        elif tag == "ul":
            self._list_style = "List Bullet"
        elif tag == "ol":
            self._list_style = "List Number"
        elif tag == "li":
            self._in_li = True
            self._para = self.doc.add_paragraph(style=self._list_style or "List Bullet")
            self._new_run()
        elif tag == "pre":
            self._in_pre = True
            self._pre_buf = []
        elif tag in ("strong", "b"):
            self._bold = True
            self._new_run()
        elif tag in ("em", "i"):
            self._italic = True
            self._new_run()
        elif tag == "code" and not self._in_pre:
            self._code = True
            self._new_run()
        elif tag == "br" and self._run is not None:
            self._run.text += "\n"
        elif tag == "blockquote":
            self._para = self.doc.add_paragraph(style="Quote")
            self._new_run()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "blockquote"):
            self._para = self._run = None
        elif tag == "li":
            self._in_li = False
            self._para = self._run = None
        elif tag in ("ul", "ol"):
            self._list_style = None
        elif tag == "pre":
            self._in_pre = False
            from docx.shared import Pt
            para = self.doc.add_paragraph()
            run = para.add_run("\n".join(self._pre_buf))
            run.font.name = "Courier New"
            run.font.size = Pt(9)
            self._para = self._run = None
        elif tag in ("strong", "b"):
            self._bold = False
            self._new_run()
        elif tag in ("em", "i"):
            self._italic = False
            self._new_run()
        elif tag == "code" and not self._in_pre:
            self._code = False
            self._new_run()

    def handle_data(self, data: str) -> None:
        if self._in_pre:
            self._pre_buf.append(data)
            return
        if self._run is not None:
            self._run.text += data


def _build_docx(md_content: str, out_path: Path) -> None:
    import mistune
    from docx import Document

    doc = Document()
    _DocxBuilder(doc).feed(mistune.html(md_content))
    doc.save(out_path)


# ---------------------------------------------------------------------------
# PDF builder
# ---------------------------------------------------------------------------

def _build_pdf(md_content: str, out_path: Path, css_content: Optional[str] = None) -> None:
    from markdown_pdf import MarkdownPdf, Section

    pdf = MarkdownPdf(toc_level=2)
    section = Section(md_content)
    if css_content:
        pdf.add_section(section, user_css=css_content)
    else:
        pdf.add_section(section)
    pdf.save(str(out_path))


# ---------------------------------------------------------------------------
# HTML builder
# ---------------------------------------------------------------------------

_DEFAULT_CSS = """\
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, sans-serif;
    font-size: 16px;
    line-height: 1.65;
    max-width: 820px;
    margin: 48px auto;
    padding: 0 24px;
    color: #1a1a1a;
}
h1, h2, h3, h4, h5, h6 {
    font-weight: 600;
    margin-top: 1.6em;
    margin-bottom: 0.4em;
}
h1 { font-size: 2em; border-bottom: 2px solid #e0e0e0; padding-bottom: 0.25em; }
h2 { font-size: 1.5em; border-bottom: 1px solid #e8e8e8; padding-bottom: 0.2em; }
code {
    background: #f5f5f5;
    border: 1px solid #e0e0e0;
    border-radius: 3px;
    padding: 1px 5px;
    font-family: "SFMono-Regular", "Consolas", "Courier New", monospace;
    font-size: 0.875em;
}
pre {
    background: #f5f5f5;
    border: 1px solid #e0e0e0;
    border-radius: 4px;
    padding: 14px 16px;
    overflow-x: auto;
}
pre code { background: none; border: none; padding: 0; font-size: 0.875em; }
blockquote {
    margin: 0;
    padding: 0 1em;
    border-left: 4px solid #d0d0d0;
    color: #555;
}
table { border-collapse: collapse; width: 100%; margin: 1em 0; }
th, td { border: 1px solid #d0d0d0; padding: 7px 12px; text-align: left; }
th { background: #f5f5f5; font-weight: 600; }
tr:nth-child(even) td { background: #fafafa; }
a { color: #0969da; text-decoration: none; }
a:hover { text-decoration: underline; }
"""


def _build_html(md_content: str, out_path: Path, css_content: Optional[str] = None) -> None:
    import mistune

    body = mistune.html(md_content)
    style = css_content if css_content is not None else _DEFAULT_CSS
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{out_path.stem}</title>
  <style>
{style}
  </style>
</head>
<body>
{body}
</body>
</html>"""
    out_path.write_text(page, encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

@app.command()
def convert(
    input_file: Annotated[Path, typer.Argument(help="Path to the .md source file")],
    out: Annotated[Optional[Path], typer.Option("--out", "-o", help="Output path stem (extension added automatically)")] = None,
    format: Annotated[Format, typer.Option("--format", "-f", help="pdf | docx | html | both (pdf+docx) | all")] = Format.both,
    css: Annotated[Optional[Path], typer.Option("--css", help="CSS file applied to PDF and HTML outputs")] = None,
    quiet: Annotated[bool, typer.Option("--quiet", help="Suppress status output")] = False,
    json_out: Annotated[bool, typer.Option("--json", help="Print output paths as JSON to stdout")] = False,
) -> None:
    global console
    if quiet or json_out:
        console = Console(quiet=True)

    err = Console(stderr=True)

    if not input_file.is_file():
        err.print(f"[red]File not found:[/red] {input_file}")
        raise typer.Exit(1)
    if input_file.suffix.lower() != ".md":
        console.print(f"[yellow]Warning:[/yellow] expected a .md file, got {input_file.suffix!r}")

    md_content = input_file.read_text(encoding="utf-8")
    stem = Path(str(out)) if out else input_file.parent / input_file.stem

    css_content: Optional[str] = None
    if css is not None:
        if css.is_file():
            css_content = css.read_text(encoding="utf-8")
        else:
            err.print(f"[yellow]Warning: CSS file not found:[/yellow] {css}")

    want_pdf = format in (Format.pdf, Format.both, Format.all_fmt)
    want_docx = format in (Format.docx, Format.both, Format.all_fmt)
    want_html = format in (Format.html, Format.all_fmt)

    outputs: dict[str, str] = {}

    if want_pdf:
        pdf_path = Path(str(stem) + ".pdf")
        with console.status("[cyan]Generating PDF...", spinner="dots"):
            _build_pdf(md_content, pdf_path, css_content)
        console.print(f"[green]✓ PDF[/green]   → {pdf_path}")
        outputs["pdf"] = str(pdf_path)

    if want_docx:
        docx_path = Path(str(stem) + ".docx")
        with console.status("[cyan]Generating DOCX...", spinner="dots"):
            _build_docx(md_content, docx_path)
        console.print(f"[green]✓ DOCX[/green]  → {docx_path}")
        outputs["docx"] = str(docx_path)

    if want_html:
        html_path = Path(str(stem) + ".html")
        with console.status("[cyan]Generating HTML...", spinner="dots"):
            _build_html(md_content, html_path, css_content)
        console.print(f"[green]✓ HTML[/green]  → {html_path}")
        outputs["html"] = str(html_path)

    if json_out:
        print(_json.dumps({"input": str(input_file), "outputs": outputs}, indent=2))


if __name__ == "__main__":
    app()
