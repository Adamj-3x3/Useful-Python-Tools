# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "beautifulsoup4",
#   "typer",
#   "rich",
# ]
# ///

"""
Convert downloaded EDGAR .htm filings to structured plain-text .txt files.
Preserves financial table alignment and SEC section headers — output is
ready for quantitative model input or upload to a Claude Project.

Usage:
    uv run tools/convert_to_text.py edgar_filings/SPRB
    uv run tools/convert_to_text.py edgar_filings/SPRB --out edgar_filings_txt/SPRB
    uv run tools/convert_to_text.py edgar_filings/AAPL --json
    uv run tools/convert_to_text.py edgar_filings/AAPL --quiet
"""

from __future__ import annotations

import json as _json
import re
from pathlib import Path
from typing import Annotated, Optional

import typer
from bs4 import BeautifulSoup
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

# Ensure UTF-8 output so Rich glyphs (→ ✓ ✗) don't crash on Windows consoles
# (cp1252) when stdout/stderr is piped or redirected.
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

app = typer.Typer(
    name="edgar-convert",
    help="Convert EDGAR .htm filings to structured plain text.",
    no_args_is_help=True,
)
console = Console()

_SGML_HEADER = re.compile(r"^\s*<DOCUMENT>.*?<TEXT>\s*", re.IGNORECASE | re.DOTALL)
_SGML_FOOTER = re.compile(r"\s*</TEXT>\s*</DOCUMENT>\s*$", re.IGNORECASE | re.DOTALL)
_NUMERIC_RE = re.compile(r"^-?\$?[\d,]+(\.\d+)?%?$")
_SEC_HEADER_RE = re.compile(r"^\s*(item\s+\d+[a-z]?\.?|part\s+[iv]+\.?)\s*", re.IGNORECASE)


def _looks_numeric(text: str) -> bool:
    """True if text resembles a financial number: '1,234', '$45.6', '(78)', '12.5%'."""
    return bool(_NUMERIC_RE.match(text.replace("(", "-").replace(")", "").strip()))


def _is_section_header(text: str) -> bool:
    """True if text looks like an SEC filing section marker."""
    if not text or len(text) > 120:
        return False
    if _SEC_HEADER_RE.match(text):
        return True
    # Short all-caps standalone lines: SIGNATURES, EXHIBITS, FORWARD-LOOKING STATEMENTS, etc.
    return text.isupper() and 3 < len(text) and len(text.split()) <= 8


def _table_to_text(table) -> str:
    """
    Render an HTML <table> as column-aligned plain text.

    - Numeric cells are right-aligned; text cells are left-aligned.
    - A separator line is inserted below the first (header) row.
    - Columns capped at 60 chars to prevent runaway widths from inline prose.
    - colspan attributes expand cells across columns for correct alignment.
    """
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells: list[str] = []
        for cell in tr.find_all(["td", "th"]):
            text = " ".join(cell.get_text(" ", strip=True).split())
            cells.append(text)
            # Expand colspan so later columns stay aligned
            cells.extend("" for _ in range(int(cell.get("colspan", 1)) - 1))
        if any(cells):
            rows.append(cells)

    if not rows:
        return ""

    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    widths = [min(max(len(row[c]) for row in rows), 60) for c in range(ncols)]

    lines: list[str] = []
    for i, row in enumerate(rows):
        parts = [
            cell[:w].rjust(w) if _looks_numeric(cell) else cell[:w].ljust(w)
            for cell, w in zip(row, widths)
        ]
        lines.append("  ".join(parts).rstrip())
        if i == 0 and len(rows) > 1:
            lines.append("  ".join("-" * w for w in widths))

    return "\n".join(lines)


def htm_to_text(raw: str) -> str:
    """
    Convert raw EDGAR HTML to structured plain text.

    Processing pipeline:
      1. Strip SGML <DOCUMENT>/<TEXT> wrappers.
      2. Replace tables innermost-first — reversed traversal ensures nested
         table cells are already plain text before the outer table is formatted,
         preventing double-processing and preserving inner structure.
      3. Decorate HTML heading tags with ASCII separator lines.
      4. Promote bold SEC section-header markers (ITEM X., PART X, etc.)
         to underlined headers.
      5. Extract all remaining text, then collapse runs of 3+ blank lines
         to 2, preserving intentional whitespace from step 2.
    """
    raw = _SGML_HEADER.sub("", raw)
    raw = _SGML_FOOTER.sub("", raw)
    soup = BeautifulSoup(raw, "html.parser")

    # Step 2 — tables (innermost first)
    for table in reversed(soup.find_all("table")):
        formatted = _table_to_text(table)
        table.replace_with(f"\n{formatted}\n" if formatted else "")

    # Step 3 — HTML heading tags
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = tag.get_text(strip=True)
        if text:
            char = "=" if tag.name in ("h1", "h2") else "-"
            width = max(len(text), 40)
            tag.replace_with(f"\n{char * width}\n{text}\n{char * width}")

    # Step 4 — bold section markers
    for tag in soup.find_all(["b", "strong"]):
        text = tag.get_text(strip=True)
        if _is_section_header(text):
            tag.replace_with(f"\n{'─' * max(len(text), 30)}\n{text}\n")

    # Step 5 — extract and normalise
    lines = [line.strip() for line in soup.get_text("\n").splitlines()]
    result: list[str] = []
    blank_run = 0
    for line in lines:
        if not line:
            blank_run += 1
            if blank_run <= 2:
                result.append(line)
        else:
            blank_run = 0
            result.append(line)

    return "\n".join(result).strip()


@app.command()
def main(
    input_dir: Annotated[Path, typer.Argument(help="Directory containing .htm/.html EDGAR filings")],
    out: Annotated[Optional[Path], typer.Option(help="Output directory (default: <input_dir>_txt)")] = None,
    quiet: Annotated[bool, typer.Option("--quiet", help="Suppress progress output")] = False,
    json_out: Annotated[bool, typer.Option("--json", help="Print results as JSON to stdout")] = False,
) -> None:
    global console
    if quiet or json_out:
        console = Console(quiet=True)

    if not input_dir.is_dir():
        Console(stderr=True).print(f"[red]Not a directory:[/red] {input_dir}")
        raise typer.Exit(1)

    out_dir = out if out else input_dir.parent / f"{input_dir.name}_txt"
    out_dir.mkdir(parents=True, exist_ok=True)

    htm_files = sorted(input_dir.glob("*.htm")) + sorted(input_dir.glob("*.html"))
    if not htm_files:
        console.print(f"[yellow]No .htm/.html files found in[/yellow] {input_dir}")
        raise typer.Exit(0)

    converted_files: list[str] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Converting {len(htm_files)} file(s)...", total=len(htm_files))
        for htm_path in htm_files:
            raw = htm_path.read_text(encoding="utf-8", errors="replace")
            text = htm_to_text(raw)
            out_path = out_dir / (htm_path.stem + ".txt")
            out_path.write_text(text, encoding="utf-8")
            converted_files.append(out_path.name)
            progress.advance(task)

    console.print(f"\n[green]✓[/green] {len(htm_files)} file(s) converted → [dim]{out_dir}[/dim]")

    if json_out:
        print(_json.dumps({
            "converted": len(converted_files),
            "output_dir": str(out_dir),
            "files": converted_files,
        }, indent=2))


if __name__ == "__main__":
    app()
