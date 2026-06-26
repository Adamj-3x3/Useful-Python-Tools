# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "yfinance>=0.2.40",
#   "pandas>=2.0.0",
#   "typer>=0.12.0",
#   "rich>=13.0.0",
# ]
# ///
"""
stock-download — Daily OHLCV downloader for equity tickers via Yahoo Finance.

Standalone usage:
    uv run tools/stock_downloader.py AAPL MSFT TSLA
    uv run tools/stock_downloader.py QUBT QBTS RGTI IONQ --start 2024-01-01
    uv run tools/stock_downloader.py DM CRSP EDIT --start 2020-01-01 --end 2022-12-31

Installed usage:
    stock-download AAPL MSFT
    stock-download QUBT QBTS RGTI IONQ --start 2024-01-01 --out my_data/
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Optional

# ── PEP 723 standalone path fix ──────────────────────────────────────────────
_here = Path(__file__).resolve().parent
_root = _here.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

# Ensure UTF-8 output so Rich glyphs (→ ✓ ✗) don't crash on Windows consoles
# (cp1252) when stdout/stderr is piped or redirected.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
# ─────────────────────────────────────────────────────────────────────────────

import typer
import yfinance as yf
from rich.console import Console
from rich.table import Table

app = typer.Typer(add_completion=False)
console = Console()
err_console = Console(stderr=True)

_DEFAULT_START = "2020-01-01"
_DEFAULT_OUT   = "stock_data"


# ── helpers ───────────────────────────────────────────────────────────────────

def _validate_date(value: Optional[str], label: str) -> Optional[str]:
    if value is None:
        return None
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return value
    except ValueError:
        err_console.print(f"[red]✗[/red] Invalid {label} date '{value}' — expected YYYY-MM-DD")
        raise typer.Exit(1)


def _pull_ticker(
    ticker: str,
    start: str,
    end: Optional[str],
    out_dir: Path,
    quiet: bool,
    no_adjust: bool = False,
) -> dict:
    """Download daily OHLCV for one ticker and save to CSV. Returns a result dict."""
    if not quiet:
        console.print(f"  [cyan]↓[/cyan] {ticker.upper()} ...", end=" ")

    try:
        end_param = end if end else date.today().strftime("%Y-%m-%d")
        df = yf.download(
            ticker,
            start=start,
            end=end_param,
            interval="1d",
            auto_adjust=not no_adjust,   # adjusts for splits/dividends; --no-adjust for raw
            progress=False,
        )

        if df.empty:
            if not quiet:
                console.print("[yellow]no data[/yellow]")
            return {"ticker": ticker.upper(), "status": "no_data", "rows": 0, "file": None}

        # Flatten MultiIndex columns that yfinance sometimes produces
        if hasattr(df.columns, "levels"):
            df.columns = [col[0] if isinstance(col, tuple) else col for col in df.columns]

        df.index.name = "date"
        df.columns = [c.lower() for c in df.columns]

        # Keep only OHLCV columns (yfinance may include extra cols)
        keep = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
        df = df[keep]

        filename = f"{ticker.upper()}_{start}_to_{end_param}.csv"
        filepath = out_dir / filename
        df.to_csv(filepath)

        rows = len(df)
        if not quiet:
            console.print(f"[green]{rows} rows → {filepath.name}[/green]")

        return {
            "ticker": ticker.upper(),
            "status": "ok",
            "rows": rows,
            "start": str(df.index[0].date()),
            "end": str(df.index[-1].date()),
            "file": str(filepath),
        }

    except Exception as exc:
        if not quiet:
            console.print(f"[red]error — {exc}[/red]")
        return {"ticker": ticker.upper(), "status": "error", "error": str(exc), "rows": 0, "file": None}


# ── CLI entry point ───────────────────────────────────────────────────────────

@app.command()
def main(
    tickers: Annotated[
        list[str],
        typer.Argument(help="One or more ticker symbols (e.g. AAPL MSFT TSLA)"),
    ],
    start: Annotated[
        str,
        typer.Option("--start", "-s", help="Start date YYYY-MM-DD (default: 2020-01-01)"),
    ] = _DEFAULT_START,
    end: Annotated[
        Optional[str],
        typer.Option("--end", "-e", help="End date YYYY-MM-DD (default: today)"),
    ] = None,
    out: Annotated[
        str,
        typer.Option("--out", "-o", help="Output directory (default: stock_data/)"),
    ] = _DEFAULT_OUT,
    no_adjust: Annotated[
        bool,
        typer.Option("--no-adjust", help="Save raw prices (not split/dividend adjusted)"),
    ] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Suppress Rich output")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print results as JSON to stdout")] = False,
):
    """
    Download daily OHLCV data for one or more equity tickers.

    Data is sourced from Yahoo Finance (no API key required) and saved as
    individual CSV files — one per ticker — to the output directory.

    By default prices are split- and dividend-adjusted (auto_adjust=True).
    Pass --no-adjust for raw prices.
    """
    _validate_date(start, "start")
    _validate_date(end, "end")

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not quiet:
        console.rule("[bold]stock-download[/bold]")
        console.print(f"  Tickers  : {', '.join(t.upper() for t in tickers)}")
        console.print(f"  Range    : {start} → {end or 'today'}")
        console.print(f"  Adjusted : {'no (raw)' if no_adjust else 'yes'}")
        console.print(f"  Output   : {out_dir}/")
        console.print()

    results = {}
    for ticker in tickers:
        result = _pull_ticker(ticker.upper(), start, end, out_dir, quiet, no_adjust)
        results[ticker.upper()] = result

    # ── summary table ─────────────────────────────────────────────────────────
    if not quiet:
        console.print()
        table = Table(show_header=True, header_style="bold")
        table.add_column("Ticker")
        table.add_column("Status")
        table.add_column("Rows", justify="right")
        table.add_column("Date Range")
        table.add_column("File")

        for t, r in results.items():
            status_str = (
                "[green]ok[/green]"       if r["status"] == "ok"
                else "[yellow]no data[/yellow]" if r["status"] == "no_data"
                else f"[red]error[/red]"
            )
            date_range = f"{r.get('start', '—')} → {r.get('end', '—')}" if r["status"] == "ok" else "—"
            filename   = Path(r["file"]).name if r.get("file") else "—"
            table.add_row(t, status_str, str(r["rows"]), date_range, filename)

        console.print(table)

        ok_count  = sum(1 for r in results.values() if r["status"] == "ok")
        err_count = len(results) - ok_count
        console.print(
            f"\n[green]✓ {ok_count} downloaded[/green]"
            + (f"  [red]✗ {err_count} failed[/red]" if err_count else "")
        )

    if as_json:
        print(json.dumps(results, indent=2))


# ── standalone entrypoint ─────────────────────────────────────────────────────
if __name__ == "__main__":
    app()
