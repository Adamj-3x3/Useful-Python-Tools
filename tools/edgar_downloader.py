# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "requests",
#   "beautifulsoup4",
#   "typer",
#   "rich",
# ]
# ///

"""
Download 10-K / 10-Q filings from SEC EDGAR for one or more tickers.

Usage:
    uv run tools/edgar_downloader.py AAPL MSFT
    uv run tools/edgar_downloader.py SPRB --start 2020-01-01 --end 2024-12-31
    uv run tools/edgar_downloader.py SPRB --forms 10-K
    uv run tools/edgar_downloader.py SPRB --include-amendments --out my_filings
    uv run tools/edgar_downloader.py AAPL --output-format txt
    uv run tools/edgar_downloader.py AAPL MSFT --output-format both --json > results.json
"""

from __future__ import annotations

import json as _json
import re
import time
from enum import Enum
from pathlib import Path
from typing import Annotated, Optional

import requests
import typer
from bs4 import BeautifulSoup
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

# Ensure UTF-8 output so Rich glyphs (→ ✓ ✗) don't crash on Windows consoles
# (cp1252) when stdout/stderr is piped or redirected.
import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

app = typer.Typer(
    name="edgar-downloader",
    help="Download 10-K/10-Q filings from SEC EDGAR.",
    no_args_is_help=True,
)
console = Console()

USER_AGENT = "Personal research script (adamjeminger@gmail.com)"
HEADERS = {"User-Agent": USER_AGENT}
TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{filename}"
REQUEST_DELAY = 0.15

_SGML_HEADER = re.compile(r"^\s*<DOCUMENT>.*?<TEXT>\s*", re.IGNORECASE | re.DOTALL)
_SGML_FOOTER = re.compile(r"\s*</TEXT>\s*</DOCUMENT>\s*$", re.IGNORECASE | re.DOTALL)
_NUMERIC_RE = re.compile(r"^-?\$?[\d,]+(\.\d+)?%?$")
_SEC_HEADER_RE = re.compile(r"^\s*(item\s+\d+[a-z]?\.?|part\s+[iv]+\.?)\s*", re.IGNORECASE)


class OutputFormat(str, Enum):
    htm = "htm"
    txt = "txt"
    both = "both"


# ---------------------------------------------------------------------------
# Inline text-conversion helpers (mirrors convert_to_text.py)
# Kept here so edgar_downloader.py stays a fully self-contained PEP 723 script.
# ---------------------------------------------------------------------------

def _looks_numeric(text: str) -> bool:
    return bool(_NUMERIC_RE.match(text.replace("(", "-").replace(")", "").strip()))


def _is_section_header(text: str) -> bool:
    if not text or len(text) > 120:
        return False
    if _SEC_HEADER_RE.match(text):
        return True
    return text.isupper() and 3 < len(text) and len(text.split()) <= 8


def _table_to_text(table) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells: list[str] = []
        for cell in tr.find_all(["td", "th"]):
            text = " ".join(cell.get_text(" ", strip=True).split())
            cells.append(text)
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
    raw = _SGML_HEADER.sub("", raw)
    raw = _SGML_FOOTER.sub("", raw)
    soup = BeautifulSoup(raw, "html.parser")

    for table in reversed(soup.find_all("table")):
        formatted = _table_to_text(table)
        table.replace_with(f"\n{formatted}\n" if formatted else "")

    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = tag.get_text(strip=True)
        if text:
            char = "=" if tag.name in ("h1", "h2") else "-"
            width = max(len(text), 40)
            tag.replace_with(f"\n{char * width}\n{text}\n{char * width}")

    for tag in soup.find_all(["b", "strong"]):
        text = tag.get_text(strip=True)
        if _is_section_header(text):
            tag.replace_with(f"\n{'─' * max(len(text), 30)}\n{text}\n")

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


# ---------------------------------------------------------------------------
# EDGAR helpers
# ---------------------------------------------------------------------------

def load_ticker_to_cik() -> dict[str, str]:
    resp = requests.get(TICKER_MAP_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return {entry["ticker"].upper(): str(entry["cik_str"]).zfill(10) for entry in data.values()}


def get_submissions(cik: str) -> dict:
    resp = requests.get(SUBMISSIONS_URL.format(cik=cik), headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json()


def iter_filing_entries(submissions: dict):
    recent = submissions["filings"]["recent"]
    keys = list(recent.keys())
    for i in range(len(recent["accessionNumber"])):
        yield {k: recent[k][i] for k in keys}

    for older in submissions["filings"].get("files", []):
        resp = requests.get(f"https://data.sec.gov/submissions/{older['name']}", headers=HEADERS, timeout=30)
        time.sleep(REQUEST_DELAY)
        resp.raise_for_status()
        data = resp.json()
        keys = list(data.keys())
        for i in range(len(data["accessionNumber"])):
            yield {k: data[k][i] for k in keys}


def collect_matching_entries(
    submissions: dict,
    target_forms: set[str],
    start: Optional[str],
    end: Optional[str],
) -> list[dict]:
    matches = []
    for entry in iter_filing_entries(submissions):
        if entry.get("form", "") not in target_forms:
            continue
        filing_date = entry.get("filingDate", "")
        if start and filing_date < start:
            continue
        if end and filing_date > end:
            continue
        if not entry.get("primaryDocument"):
            continue
        matches.append(entry)
    return matches


def download_filings(
    ticker: str,
    cik: str,
    out_dir: Path,
    forms: list[str],
    start: Optional[str],
    end: Optional[str],
    include_amendments: bool,
    output_format: OutputFormat,
) -> dict:
    submissions = get_submissions(cik)
    company_name = submissions.get("name", ticker)

    target_forms: set[str] = set(forms)
    if include_amendments:
        target_forms |= {f"{f}/A" for f in forms}

    ticker_dir = out_dir / ticker
    ticker_dir.mkdir(parents=True, exist_ok=True)

    console.print(f"  [dim]Scanning filings for[/dim] [bold]{ticker} — {company_name}[/bold]")
    entries = collect_matching_entries(submissions, target_forms, start, end)

    if not entries:
        console.print("  [yellow]No matching filings found.[/yellow]")
        return {"saved": 0, "skipped": 0, "errors": 0, "output_dir": str(ticker_dir), "files": []}

    save_htm = output_format in (OutputFormat.htm, OutputFormat.both)
    save_txt = output_format in (OutputFormat.txt, OutputFormat.both)
    result: dict = {"saved": 0, "skipped": 0, "errors": 0, "output_dir": str(ticker_dir), "files": []}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task(f"  Downloading {len(entries)} filing(s)...", total=len(entries))

        for entry in entries:
            accession = entry["accessionNumber"]
            accession_nodash = accession.replace("-", "")
            primary_doc = entry["primaryDocument"]
            filing_date = entry["filingDate"]
            form = entry["form"]

            ext = Path(primary_doc).suffix or ".htm"
            base = f"{filing_date}_{form.replace('/', '-')}_{accession}"
            htm_path = ticker_dir / (base + ext)
            txt_path = ticker_dir / (base + ".txt")

            already_have = (not save_htm or htm_path.exists()) and (not save_txt or txt_path.exists())
            if already_have:
                result["skipped"] += 1
                progress.advance(task)
                continue

            url = ARCHIVE_URL.format(
                cik=cik.lstrip("0") or "0",
                accession_nodash=accession_nodash,
                filename=primary_doc,
            )
            try:
                resp = requests.get(url, headers=HEADERS, timeout=30)
                time.sleep(REQUEST_DELAY)
                resp.raise_for_status()
                raw_bytes = resp.content
            except requests.RequestException as e:
                console.print(f"  [red]ERROR[/red] {url}: {e}")
                result["errors"] += 1
                progress.advance(task)
                continue

            if save_htm:
                htm_path.write_bytes(raw_bytes)
                result["files"].append(htm_path.name)

            if save_txt:
                text = htm_to_text(raw_bytes.decode("utf-8", errors="replace"))
                txt_path.write_text(text, encoding="utf-8")
                result["files"].append(txt_path.name)

            result["saved"] += 1
            progress.advance(task)

    grid = Table.grid(padding=(0, 2))
    grid.add_row("[green]✓ Saved[/green]", str(result["saved"]))
    grid.add_row("[dim]⊘ Skipped (exists)[/dim]", str(result["skipped"]))
    if result["errors"]:
        grid.add_row("[red]✗ Errors[/red]", str(result["errors"]))
    grid.add_row("[dim]Output[/dim]", str(ticker_dir))
    console.print(grid)

    return result


@app.command()
def main(
    tickers: Annotated[list[str], typer.Argument(help="Ticker symbols, e.g. AAPL MSFT")],
    start: Annotated[Optional[str], typer.Option(help="Start date YYYY-MM-DD (inclusive)")] = None,
    end: Annotated[Optional[str], typer.Option(help="End date YYYY-MM-DD (inclusive)")] = None,
    forms: Annotated[str, typer.Option(help="Comma-separated SEC form types")] = "10-K,10-Q",
    include_amendments: Annotated[bool, typer.Option("--include-amendments", help="Also pull /A amendments")] = False,
    out: Annotated[Path, typer.Option(help="Root output directory")] = Path("edgar_filings"),
    output_format: Annotated[OutputFormat, typer.Option("--output-format", help="Save as htm, txt, or both")] = OutputFormat.htm,
    quiet: Annotated[bool, typer.Option("--quiet", help="Suppress all Rich output")] = False,
    json_out: Annotated[bool, typer.Option("--json", help="Print results as JSON to stdout")] = False,
) -> None:
    global console
    if quiet or json_out:
        console = Console(quiet=True)

    form_list = [f.strip().upper() for f in forms.split(",") if f.strip()]
    out.mkdir(parents=True, exist_ok=True)

    with console.status("[cyan]Loading ticker → CIK map from SEC...", spinner="dots"):
        try:
            ticker_map = load_ticker_to_cik()
        except requests.RequestException as e:
            Console(stderr=True).print(f"[red]Failed to load ticker map:[/red] {e}")
            raise typer.Exit(1)

    all_results: dict[str, dict] = {}

    for ticker in tickers:
        ticker_u = ticker.upper()
        console.rule(f"[bold cyan]{ticker_u}")
        cik = ticker_map.get(ticker_u)
        if not cik:
            console.print(f"  [red]Ticker not found:[/red] {ticker_u}")
            all_results[ticker_u] = {"error": "ticker not found"}
            continue
        try:
            result = download_filings(
                ticker_u, cik, out, form_list, start, end, include_amendments, output_format
            )
            all_results[ticker_u] = result
        except requests.RequestException as e:
            console.print(f"  [red]Network error:[/red] {e}")
            all_results[ticker_u] = {"error": str(e)}
        time.sleep(REQUEST_DELAY)

    console.print("\n[bold green]Done.[/bold green]")

    if json_out:
        print(_json.dumps(all_results, indent=2))


if __name__ == "__main__":
    app()
