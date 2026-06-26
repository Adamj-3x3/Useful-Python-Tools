# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "typer",
#   "rich",
#   "questionary",
#   "requests",
#   "beautifulsoup4",
#   "markdown-pdf",
#   "python-docx",
#   "mistune",
#   "yfinance>=0.2.40",
#   "pandas>=2.0.0",
# ]
# ///

"""
Interactive launcher — run `py-tools` after installing, or `uv run tools/cli.py` standalone.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure `tools.*` is importable when run as a standalone script via `uv run tools/cli.py`.
# When installed as a package the `tools` namespace is already on sys.path; the insert is a no-op.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# Ensure UTF-8 output so Rich glyphs (→ ✓ ✗) don't crash on Windows consoles
# (cp1252) when stdout/stderr is piped or redirected.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

import click
import questionary
import typer
from rich.console import Console
from rich.panel import Panel

app = typer.Typer(
    name="py-tools",
    help="Interactive launcher for SEC and Markdown workflow tools.",
    add_completion=False,
)
_console = Console()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clear() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _ask(prompt_fn, *args, **kwargs):
    """Run a questionary prompt. Returns None when user cancels with Ctrl+C."""
    return prompt_fn(*args, **kwargs).ask()


def _invoke(sub_app: typer.Typer, args: list[str]) -> None:
    """Call a Typer sub-app programmatically; swallow Click lifecycle exceptions."""
    try:
        sub_app(args=args, standalone_mode=False)
    except click.exceptions.Exit:
        pass
    except click.exceptions.Abort:
        _console.print("\n[yellow]Cancelled.[/yellow]")
    except Exception as exc:
        _console.print(f"[red]Error:[/red] {exc}")


# ---------------------------------------------------------------------------
# SEC Download
# ---------------------------------------------------------------------------

def _run_sec_download() -> None:
    _clear()
    _console.rule("[bold cyan]SEC Filing Downloader[/bold cyan]")
    _console.print()

    raw = _ask(questionary.text, "Ticker symbols (space-separated, e.g. AAPL MSFT TSLA):")
    if not raw:
        return
    tickers = raw.replace(",", " ").split()

    forms_choice = _ask(
        questionary.select,
        "Form types to download:",
        choices=[
            "10-K and 10-Q  (annual + quarterly)",
            "10-K only      (annual reports)",
            "10-Q only      (quarterly reports)",
            "Custom         (enter manually)",
        ],
    )
    if forms_choice is None:
        return
    if forms_choice.startswith("10-K and 10-Q"):
        forms = "10-K,10-Q"
    elif forms_choice.startswith("10-K only"):
        forms = "10-K"
    elif forms_choice.startswith("10-Q only"):
        forms = "10-Q"
    else:
        custom = _ask(questionary.text, "Form types (comma-separated, e.g. 10-K,10-K/A):")
        if not custom:
            return
        forms = custom.strip()

    fmt_choice = _ask(
        questionary.select,
        "Output format:",
        choices=[
            "htm   — raw HTML (default)",
            "txt   — plain text (tables + headers preserved)",
            "both  — HTML and plain text",
        ],
    )
    if fmt_choice is None:
        return
    fmt = fmt_choice.split()[0]  # "htm", "txt", "both"

    use_dates = _ask(questionary.confirm, "Restrict to a date range?", default=False)
    start = end = None
    if use_dates:
        start = (_ask(questionary.text, "Start date (YYYY-MM-DD):") or "").strip() or None
        end   = (_ask(questionary.text, "End date   (YYYY-MM-DD):") or "").strip() or None

    include_amendments = _ask(
        questionary.confirm, "Include amendments (10-K/A, 10-Q/A)?", default=False
    )
    if include_amendments is None:
        return

    raw_out = _ask(questionary.text, "Output directory  [edgar_filings]:")
    out_dir = (raw_out or "").strip() or "edgar_filings"

    from tools.edgar_downloader import app as edgar_app

    args = [*tickers, "--forms", forms, "--out", out_dir, "--output-format", fmt]
    if start:
        args += ["--start", start]
    if end:
        args += ["--end", end]
    if include_amendments:
        args.append("--include-amendments")

    _clear()
    _invoke(edgar_app, args)


# ---------------------------------------------------------------------------
# SEC Convert
# ---------------------------------------------------------------------------

def _run_sec_convert() -> None:
    _clear()
    _console.rule("[bold cyan]EDGAR → Plain Text Converter[/bold cyan]")
    _console.print()

    input_dir = _ask(questionary.path, "Path to folder containing EDGAR .htm files:")
    if not input_dir:
        return

    raw_out = _ask(questionary.text, "Output directory  [auto: <input>_txt/]:")
    out_dir = (raw_out or "").strip() or None

    from tools.convert_to_text import app as convert_app

    args = [input_dir.strip()]
    if out_dir:
        args += ["--out", out_dir]

    _clear()
    _invoke(convert_app, args)


# ---------------------------------------------------------------------------
# Stock Download
# ---------------------------------------------------------------------------

def _run_stock_download() -> None:
    _clear()
    _console.rule("[bold cyan]Stock Data Downloader[/bold cyan]")
    _console.print()

    raw = _ask(questionary.text, "Ticker symbols (space-separated, e.g. AAPL MSFT TSLA):")
    if not raw:
        return
    tickers = raw.replace(",", " ").split()

    start = (_ask(questionary.text, "Start date (YYYY-MM-DD)  [2020-01-01]:") or "").strip() or "2020-01-01"
    end   = (_ask(questionary.text, "End date   (YYYY-MM-DD)  [today]:") or "").strip() or None

    raw_out = _ask(questionary.text, "Output directory  [stock_data]:")
    out_dir = (raw_out or "").strip() or "stock_data"

    no_adjust = _ask(questionary.confirm, "Use raw (unadjusted) prices?", default=False)
    if no_adjust is None:
        return

    from tools.stock_downloader import app as stock_app

    args = [*tickers, "--start", start, "--out", out_dir]
    if end:
        args += ["--end", end]
    if no_adjust:
        args.append("--no-adjust")

    _clear()
    _invoke(stock_app, args)


# ---------------------------------------------------------------------------
# Crypto Download
# ---------------------------------------------------------------------------

def _run_crypto_download() -> None:
    _clear()
    _console.rule("[bold cyan]Crypto Data Downloader[/bold cyan]")
    _console.print()

    raw = _ask(questionary.text, "Symbols (space-separated, e.g. BTC ETH SOL):")
    if not raw:
        return
    symbols = raw.replace(",", " ").split()

    interval_choice = _ask(
        questionary.select,
        "Candle interval:",
        choices=[
            "1d   — daily (default)",
            "1h   — hourly",
            "15m  — 15 minutes",
            "5m   — 5 minutes",
            "1m   — 1 minute",
        ],
    )
    if interval_choice is None:
        return
    interval = interval_choice.split()[0]  # "1d", "1h", "15m", "5m", "1m"

    start = (_ask(questionary.text, "Start date (YYYY-MM-DD)  [2020-01-01]:") or "").strip() or "2020-01-01"
    end   = (_ask(questionary.text, "End date   (YYYY-MM-DD)  [today]:") or "").strip() or None

    raw_out = _ask(questionary.text, "Output directory  [crypto_data]:")
    out_dir = (raw_out or "").strip() or "crypto_data"

    from tools.crypto_downloader import app as crypto_app

    args = [*symbols, "--interval", interval, "--start", start, "--out", out_dir]
    if end:
        args += ["--end", end]

    _clear()
    _invoke(crypto_app, args)


# ---------------------------------------------------------------------------
# MD Convert
# ---------------------------------------------------------------------------

def _run_md_convert() -> None:
    _clear()
    _console.rule("[bold cyan]Markdown Converter[/bold cyan]")
    _console.print()

    input_file = _ask(questionary.path, "Path to the .md file:")
    if not input_file:
        return

    fmt_choice = _ask(
        questionary.select,
        "Output format:",
        choices=[
            "both — PDF + DOCX (default)",
            "pdf  — PDF only",
            "docx — DOCX only",
            "html — HTML only",
            "all  — PDF + DOCX + HTML",
        ],
    )
    if fmt_choice is None:
        return
    fmt = fmt_choice.split()[0]  # "both", "pdf", "docx", "html", "all"

    use_css = _ask(questionary.confirm, "Apply a custom CSS file?", default=False)
    css_file = None
    if use_css:
        raw_css = _ask(questionary.path, "Path to .css file:")
        css_file = (raw_css or "").strip() or None

    raw_out = _ask(questionary.text, "Output path stem  [same folder as input]:")
    out_stem = (raw_out or "").strip() or None

    from tools.md_converter import app as md_app

    args = [input_file.strip(), "--format", fmt]
    if css_file:
        args += ["--css", css_file]
    if out_stem:
        args += ["--out", out_stem]

    _clear()
    _invoke(md_app, args)


# ---------------------------------------------------------------------------
# Main menu
# ---------------------------------------------------------------------------

@app.command()
def main() -> None:
    _clear()
    _console.print(
        Panel.fit(
            "[bold]py-workflow-utilities[/bold]\n"
            "[dim]SEC research · document workflow · zero-friction CLI[/dim]",
            border_style="cyan",
            padding=(0, 3),
        )
    )
    _console.print()

    tool = _ask(
        questionary.select,
        "What tool do you need?",
        choices=[
            "Download SEC Filings",
            "Download Stock Data",
            "Download Crypto Data",
            "Convert SEC HTML to Text",
            "Convert Markdown to PDF / DOCX / HTML",
            "Exit",
        ],
    )

    if tool == "Download SEC Filings":
        _run_sec_download()
    elif tool == "Download Stock Data":
        _run_stock_download()
    elif tool == "Download Crypto Data":
        _run_crypto_download()
    elif tool == "Convert SEC HTML to Text":
        _run_sec_convert()
    elif tool == "Convert Markdown to PDF / DOCX / HTML":
        _run_md_convert()


if __name__ == "__main__":
    app()
