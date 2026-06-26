# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "requests>=2.31.0",
#   "pandas>=2.0.0",
#   "typer>=0.12.0",
#   "rich>=13.0.0",
# ]
# ///
"""
crypto-download — Historical OHLCV downloader for crypto via the Coinbase public API.

No API key required, US-accessible. Supports 1m / 5m / 15m / 1h / 1d candles.
Pairs are quoted against USD (e.g. BTC → BTC-USD); pass a full pair to override.

Standalone usage:
    uv run tools/crypto_downloader.py BTC ETH
    uv run tools/crypto_downloader.py SOL --interval 1h --start 2024-01-01
    uv run tools/crypto_downloader.py BTC-USD --interval 1m --start 2024-06-01 --end 2024-06-02

Installed usage:
    crypto-download BTC ETH
    crypto-download UNI AAVE --interval 1h --start 2024-01-01 --out my_data/
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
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

import pandas as pd
import requests
import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(add_completion=False)
console = Console()
err_console = Console(stderr=True)

_DEFAULT_START = "2020-01-01"
_DEFAULT_OUT   = "crypto_data"
_DEFAULT_QUOTE = "USD"

# Candle interval → (granularity in seconds, label)
_INTERVALS: dict[str, tuple[int, str]] = {
    "1m":  (60,    "1m"),
    "5m":  (300,   "5m"),
    "15m": (900,   "15m"),
    "1h":  (3600,  "1h"),
    "1d":  (86400, "1d"),
}

_COINBASE_URL = "https://api.exchange.coinbase.com/products/{product_id}/candles"
_MAX_CANDLES_PER_REQUEST = 300
_REQUEST_DELAY = 0.35  # ~3 req/sec — well under Coinbase's public rate limit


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


def _product_id(symbol: str) -> str:
    """Turn a bare symbol into a Coinbase product id (BTC → BTC-USD)."""
    s = symbol.strip().upper()
    return s if "-" in s else f"{s}-{_DEFAULT_QUOTE}"


def _fetch_candles(product_id: str, granularity: int, start: datetime, end: datetime) -> list[list]:
    """Paginate the Coinbase candles endpoint backwards in time. Returns raw rows."""
    url = _COINBASE_URL.format(product_id=product_id)
    all_candles: list[list] = []
    current_end = end

    while current_end > start:
        batch_start = max(start, current_end - timedelta(seconds=_MAX_CANDLES_PER_REQUEST * granularity))
        params = {
            "granularity": granularity,
            "start": batch_start.isoformat(),
            "end": current_end.isoformat(),
        }
        resp = requests.get(url, params=params, timeout=30)

        if resp.status_code == 404:
            raise LookupError(f"{product_id} not found on Coinbase")
        if resp.status_code == 400:
            raise ValueError(f"bad request — {resp.text}")
        if resp.status_code != 200:
            # transient server/rate error — back off and retry
            time.sleep(5)
            continue

        data = resp.json()
        if not data:
            break

        all_candles.extend(data)
        oldest = min(row[0] for row in data)
        current_end = datetime.fromtimestamp(oldest, tz=timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        time.sleep(_REQUEST_DELAY)

    return all_candles


def _pull_symbol(
    symbol: str,
    interval: str,
    start: str,
    end: Optional[str],
    out_dir: Path,
    quiet: bool,
) -> dict:
    """Download OHLCV candles for one symbol and save to CSV. Returns a result dict."""
    product_id = _product_id(symbol)
    granularity, label = _INTERVALS[interval]

    start_dt = datetime.strptime(start, "%Y-%m-%d")
    end_str = end if end else datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")
    # inclusive end-of-day so the final day's candles are captured
    end_dt = datetime.strptime(end_str, "%Y-%m-%d") + timedelta(days=1) - timedelta(seconds=1)

    try:
        if quiet:
            rows = _fetch_candles(product_id, granularity, start_dt, end_dt)
        else:
            with console.status(f"[cyan]↓[/cyan] {product_id} ({label}) ...", spinner="dots"):
                rows = _fetch_candles(product_id, granularity, start_dt, end_dt)

        if not rows:
            if not quiet:
                console.print(f"  [cyan]↓[/cyan] {product_id} ({label}) ... [yellow]no data[/yellow]")
            return {"symbol": product_id, "status": "no_data", "rows": 0, "file": None}

        # Coinbase candle format: [time, low, high, open, close, volume]
        df = pd.DataFrame(rows, columns=["timestamp", "low", "high", "open", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
        df = df[["timestamp", "open", "high", "low", "close", "volume"]]
        df = df.sort_values("timestamp").drop_duplicates(subset="timestamp").reset_index(drop=True)
        df = df[(df["timestamp"] >= start_dt) & (df["timestamp"] <= end_dt)]

        if df.empty:
            if not quiet:
                console.print(f"  [cyan]↓[/cyan] {product_id} ({label}) ... [yellow]no data[/yellow]")
            return {"symbol": product_id, "status": "no_data", "rows": 0, "file": None}

        filename = f"{product_id}_{label}_{start}_to_{end_str}.csv"
        filepath = out_dir / filename
        df.to_csv(filepath, index=False)

        n = len(df)
        if not quiet:
            console.print(f"  [cyan]↓[/cyan] {product_id} ({label}) ... [green]{n} candles → {filepath.name}[/green]")

        return {
            "symbol": product_id,
            "status": "ok",
            "rows": n,
            "start": str(df["timestamp"].iloc[0]),
            "end": str(df["timestamp"].iloc[-1]),
            "file": str(filepath),
        }

    except (LookupError, ValueError) as exc:
        if not quiet:
            console.print(f"  [cyan]↓[/cyan] {product_id} ({label}) ... [red]error — {exc}[/red]")
        return {"symbol": product_id, "status": "error", "error": str(exc), "rows": 0, "file": None}
    except Exception as exc:
        if not quiet:
            console.print(f"  [cyan]↓[/cyan] {product_id} ({label}) ... [red]error — {exc}[/red]")
        return {"symbol": product_id, "status": "error", "error": str(exc), "rows": 0, "file": None}


# ── CLI entry point ───────────────────────────────────────────────────────────

@app.command()
def main(
    symbols: Annotated[
        list[str],
        typer.Argument(help="One or more symbols (e.g. BTC ETH SOL) or full pairs (BTC-USD)"),
    ],
    interval: Annotated[
        str,
        typer.Option("--interval", "-i", help="Candle size: 1m | 5m | 15m | 1h | 1d (default: 1d)"),
    ] = "1d",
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
        typer.Option("--out", "-o", help="Output directory (default: crypto_data/)"),
    ] = _DEFAULT_OUT,
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Suppress Rich output")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print results as JSON to stdout")] = False,
):
    """
    Download historical OHLCV candles for one or more crypto symbols.

    Data is sourced from the Coinbase public API (no API key required) and saved
    as individual CSV files — one per symbol — to the output directory. Symbols
    are quoted against USD automatically (BTC → BTC-USD); pass a full pair to override.
    """
    interval = interval.lower()
    if interval not in _INTERVALS:
        err_console.print(
            f"[red]✗[/red] Invalid interval '{interval}' — choose one of: {', '.join(_INTERVALS)}"
        )
        raise typer.Exit(1)

    _validate_date(start, "start")
    _validate_date(end, "end")

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not quiet:
        console.rule("[bold]crypto-download[/bold]")
        console.print(f"  Symbols  : {', '.join(_product_id(s) for s in symbols)}")
        console.print(f"  Interval : {interval}")
        console.print(f"  Range    : {start} → {end or 'today'}")
        console.print(f"  Output   : {out_dir}/")
        console.print()

    results = {}
    for symbol in symbols:
        result = _pull_symbol(symbol, interval, start, end, out_dir, quiet)
        results[result["symbol"]] = result

    # ── summary table ─────────────────────────────────────────────────────────
    if not quiet:
        console.print()
        table = Table(show_header=True, header_style="bold")
        table.add_column("Symbol")
        table.add_column("Status")
        table.add_column("Candles", justify="right")
        table.add_column("Date Range")
        table.add_column("File")

        for s, r in results.items():
            status_str = (
                "[green]ok[/green]"       if r["status"] == "ok"
                else "[yellow]no data[/yellow]" if r["status"] == "no_data"
                else f"[red]error[/red]"
            )
            date_range = f"{r.get('start', '—')} → {r.get('end', '—')}" if r["status"] == "ok" else "—"
            filename   = Path(r["file"]).name if r.get("file") else "—"
            table.add_row(s, status_str, str(r["rows"]), date_range, filename)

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
