# Useful Python Tools

A collection of CLI tools for financial research and document workflows — SEC filings, stock and crypto price history, and Markdown conversion. Install once globally — then a single command guides you through everything with an interactive menu.

---

## Tools

| Command | Script | What it does |
|---|---|---|
| `sec-download` | [`tools/edgar_downloader.py`](tools/edgar_downloader.py) | Download 10-K / 10-Q filings from SEC EDGAR by ticker |
| `sec-convert` | [`tools/convert_to_text.py`](tools/convert_to_text.py) | Convert EDGAR filings → structured `.txt` with preserved tables and headers |
| `stock-download` | [`tools/stock_downloader.py`](tools/stock_downloader.py) | Download daily OHLCV price history for equity tickers via Yahoo Finance |
| `crypto-download` | [`tools/crypto_downloader.py`](tools/crypto_downloader.py) | Download OHLCV candles (1m–1d) for crypto via the Coinbase public API |
| `md-convert` | [`tools/md_converter.py`](tools/md_converter.py) | Convert `.md` to `.pdf`, `.docx`, and/or `.html` (no Pandoc required) |

---

## Quick Start — Two Commands

```bash
# 1. Install (requires uv — see below if you don't have it)
uv tool install git+https://github.com/Adamj-3x3/Useful-Python-Tools

# 2. Launch
py-tools
```

That's it. `py-tools` opens an interactive arrow-key menu and walks you through every option — no flags to memorize, no documentation to read first.

```
╭──────────────────────────────────────────────────────────╮
│   py-workflow-utilities                                  │
│   SEC research · document workflow · zero-friction CLI   │
╰──────────────────────────────────────────────────────────╯

? What tool do you need?
❯ Download SEC Filings
  Download Stock Data
  Download Crypto Data
  Convert SEC HTML to Text
  Convert Markdown to PDF / DOCX / HTML
  Exit
```

> **Don't have `uv`?** Install it in one line:
> ```bash
> # Windows
> winget install astral-sh.uv
>
> # macOS / Linux
> curl -LsSf https://astral.sh/uv/install.sh | sh
> ```

---

## Installation

### Global install — `uv tool install` (recommended)

Installs the package into a dedicated isolated environment and registers `py-tools`, `sec-download`, `sec-convert`, `stock-download`, `crypto-download`, and `md-convert` in your `PATH`. Run them from **any directory, forever**.

```bash
uv tool install git+https://github.com/Adamj-3x3/Useful-Python-Tools
```

To upgrade to the latest version:

```bash
uv tool upgrade py-workflow-utilities
```

To uninstall:

```bash
uv tool uninstall py-workflow-utilities
```

---

### Per-script, no install — `uv run`

Clone or download a single script and run it directly. `uv` reads the [PEP 723](https://peps.python.org/pep-0723/) inline dependency header and auto-installs everything into an isolated cache. No global install, no virtualenv setup.

```bash
uv run tools/cli.py                          # interactive launcher, standalone
uv run tools/edgar_downloader.py AAPL MSFT
uv run tools/convert_to_text.py edgar_filings/AAPL
uv run tools/stock_downloader.py AAPL MSFT
uv run tools/crypto_downloader.py BTC ETH
uv run tools/md_converter.py report.md
```

---

### Traditional — `pip` + `requirements.txt`

```bash
python -m venv .venv
source .venv/bin/activate        # macOS / Linux
.venv\Scripts\activate           # Windows

pip install -r requirements.txt

python tools/edgar_downloader.py AAPL MSFT
```

---

## Interactive Mode — `py-tools`

`py-tools` is the primary entry point. It clears the terminal, presents a tool-selection menu, then steps through each option with prompts — you never need to remember a flag name.

**SEC Filing Downloader prompts:**
- Ticker symbols
- Form types (10-K+10-Q / 10-K / 10-Q / custom)
- Output format (htm / txt / both)
- Date range (optional)
- Include amendments (yes/no)
- Output directory

**Stock Data Downloader prompts:**
- Ticker symbols
- Start date (default: 2020-01-01)
- End date (optional; defaults to today)
- Output directory (optional; defaults to `stock_data/`)
- Use raw (unadjusted) prices (yes/no)

**Crypto Data Downloader prompts:**
- Symbols (quoted against USD automatically, e.g. BTC → BTC-USD)
- Candle interval (1d / 1h / 15m / 5m / 1m)
- Start date (default: 2020-01-01)
- End date (optional; defaults to today)
- Output directory (optional; defaults to `crypto_data/`)

**EDGAR → Plain Text prompts:**
- Path to the folder of `.htm` files
- Output directory (optional; defaults to `<input>_txt/`)

**Markdown Converter prompts:**
- Path to `.md` file
- Output format (both / pdf / docx / html / all)
- Custom CSS file (optional)
- Output path stem (optional)

Press `Enter` to accept a default shown in brackets. Press `Ctrl+C` at any point to exit cleanly.

---

## CLI Reference

The individual commands remain available for scripting, automation, and piping. They all support `--quiet` (suppress Rich output) and `--json` (print structured JSON to stdout).

### `sec-download` — SEC Filing Downloader

Downloads 10-K and 10-Q filings from [SEC EDGAR](https://www.sec.gov/edgar). No API key or account required.

```bash
# Download 10-K and 10-Q for multiple tickers
sec-download AAPL MSFT TSLA

# Annual reports only, specific date range
sec-download SPRB --forms 10-K --start 2020-01-01 --end 2024-12-31

# Download and convert to plain text in one step
sec-download AAPL --output-format txt

# Save both the original .htm and the converted .txt
sec-download AAPL --output-format both

# Include 10-K/A and 10-Q/A amendments
sec-download AAPL --include-amendments

# Pipe structured results to a file or downstream tool
sec-download AAPL MSFT --json > results.json

# Suppress all output (for use in scripts)
sec-download AAPL --quiet
```

| Option | Default | Description |
|---|---|---|
| `--forms` | `10-K,10-Q` | Comma-separated SEC form types |
| `--start` | — | Earliest filing date `YYYY-MM-DD` |
| `--end` | — | Latest filing date `YYYY-MM-DD` |
| `--include-amendments` | off | Also pull 10-K/A and 10-Q/A |
| `--out` | `edgar_filings/` | Root output directory |
| `--output-format` | `htm` | `htm`, `txt`, or `both` |
| `--quiet` | off | Suppress all Rich output |
| `--json` | off | Print results as JSON to stdout |

**JSON output schema:**
```json
{
  "AAPL": {
    "saved": 5,
    "skipped": 0,
    "errors": 0,
    "output_dir": "edgar_filings/AAPL",
    "files": ["2024-01-28_10-K_0000320193-24-000123.htm"]
  }
}
```

---

### `sec-convert` — EDGAR → Structured Plain Text

Strips HTML markup and SGML wrappers from EDGAR `.htm` files. Unlike a simple tag-stripper, this tool:

- **Preserves financial table structure** — columns are width-aligned, numeric cells right-aligned, a separator marks the header row
- **Promotes section headers** — `ITEM X.`, `PART X`, and all-caps section titles decorated with ASCII separators
- **Handles nested tables** — inner tables formatted first so outer tables maintain correct column alignment

Output is suitable for direct use in quantitative models or upload to a Claude Project.

```bash
# Convert all filings for one ticker
sec-convert edgar_filings/AAPL

# Custom output directory
sec-convert edgar_filings/AAPL --out clean_text/AAPL

# Machine-readable output
sec-convert edgar_filings/AAPL --json

# Silent (for use in scripts)
sec-convert edgar_filings/AAPL --quiet
```

| Option | Default | Description |
|---|---|---|
| `--out` | `<input_dir>_txt/` | Output directory |
| `--quiet` | off | Suppress progress output |
| `--json` | off | Print results as JSON to stdout |

**Typical end-to-end workflow:**

```bash
# Option A — two steps, maximum control
sec-download AAPL --forms 10-K --start 2022-01-01
sec-convert edgar_filings/AAPL
# Upload files from edgar_filings/AAPL_txt/ to your Claude Project

# Option B — single step via --output-format txt
sec-download AAPL --forms 10-K --output-format txt
# Upload files from edgar_filings/AAPL/ directly
```

**JSON output schema:**
```json
{
  "converted": 3,
  "output_dir": "edgar_filings/AAPL_txt",
  "files": ["2024-01-28_10-K_0000320193-24-000123.txt"]
}
```

---

### `stock-download` — Stock Data Downloader

Downloads daily OHLCV (open, high, low, close, volume) price history from Yahoo Finance. No API key or account required. Each ticker is saved as its own CSV file.

```bash
# Download price history for multiple tickers (default: 2020-01-01 to today)
stock-download AAPL MSFT TSLA

# Custom date range
stock-download QUBT QBTS RGTI IONQ --start 2024-01-01 --end 2024-12-31

# Specify output directory
stock-download AAPL --out my_data/

# Raw (unadjusted) prices — not corrected for splits or dividends
stock-download AAPL --no-adjust

# Machine-readable output
stock-download AAPL MSFT --json > results.json

# Suppress all output (for use in scripts)
stock-download AAPL --quiet
```

| Option | Default | Description |
|---|---|---|
| `--start` / `-s` | `2020-01-01` | Start date `YYYY-MM-DD` |
| `--end` / `-e` | today | End date `YYYY-MM-DD` |
| `--out` / `-o` | `stock_data/` | Output directory |
| `--no-adjust` | off | Save raw prices (not split/dividend adjusted) |
| `--quiet` / `-q` | off | Suppress all Rich output |
| `--json` | off | Print results as JSON to stdout |

Output filenames follow the pattern `TICKER_START_to_END.csv`.

**JSON output schema:**
```json
{
  "AAPL": {
    "ticker": "AAPL",
    "status": "ok",
    "rows": 1259,
    "start": "2020-01-02",
    "end": "2024-12-31",
    "file": "stock_data/AAPL_2020-01-01_to_2024-12-31.csv"
  }
}
```

---

### `crypto-download` — Crypto Data Downloader

Downloads historical OHLCV candles from the [Coinbase public API](https://docs.cloud.coinbase.com/exchange/reference). No API key or account required, and US-accessible. Unlike daily-only equity data, this supports true intraday candles down to 1-minute resolution. Each symbol is saved as its own CSV file.

Symbols are quoted against USD automatically (`BTC` → `BTC-USD`); pass a full pair to override the quote currency.

```bash
# Daily candles for multiple coins (default: 2020-01-01 to today)
crypto-download BTC ETH SOL

# Hourly candles over a custom range
crypto-download SOL --interval 1h --start 2024-01-01 --end 2024-06-30

# Minute-level data for a single day
crypto-download BTC-USD --interval 1m --start 2024-06-01 --end 2024-06-02

# Specify output directory
crypto-download ETH --out my_data/

# Machine-readable output
crypto-download BTC ETH --json > results.json

# Suppress all output (for use in scripts)
crypto-download BTC --quiet
```

| Option | Default | Description |
|---|---|---|
| `--interval` / `-i` | `1d` | Candle size: `1m`, `5m`, `15m`, `1h`, `1d` |
| `--start` / `-s` | `2020-01-01` | Start date `YYYY-MM-DD` |
| `--end` / `-e` | today | End date `YYYY-MM-DD` |
| `--out` / `-o` | `crypto_data/` | Output directory |
| `--quiet` / `-q` | off | Suppress all Rich output |
| `--json` | off | Print results as JSON to stdout |

Output filenames follow the pattern `PAIR_INTERVAL_START_to_END.csv` (e.g. `BTC-USD_1h_2024-01-01_to_2024-06-30.csv`).

> **Note:** intraday requests over long ranges can require many paginated API calls (300 candles each). A multi-year 1-minute pull is large and slow — prefer coarser intervals for wide ranges.

**JSON output schema:**
```json
{
  "BTC-USD": {
    "symbol": "BTC-USD",
    "status": "ok",
    "rows": 4344,
    "start": "2024-01-01 00:00:00",
    "end": "2024-06-30 23:00:00",
    "file": "crypto_data/BTC-USD_1h_2024-01-01_to_2024-06-30.csv"
  }
}
```

---

### `md-convert` — Markdown Converter

Converts `.md` files to `.pdf`, `.docx`, and/or `.html`. Runs entirely on Python — no Pandoc, LibreOffice, or system binaries required.

```bash
# Convert to both PDF and DOCX (default)
md-convert report.md

# Single format
md-convert report.md --format pdf
md-convert report.md --format docx
md-convert report.md --format html

# All three formats at once
md-convert report.md --format all

# Custom CSS for PDF and HTML output
md-convert report.md --css brand.css

# Custom output path stem (extensions added automatically)
md-convert report.md --out ~/Documents/report

# Machine-readable output
md-convert report.md --format all --json
```

| Option | Default | Description |
|---|---|---|
| `--format` / `-f` | `both` | `pdf`, `docx`, `html`, `both` (pdf+docx), `all` |
| `--css` | — | CSS file applied to PDF and HTML outputs |
| `--out` / `-o` | same dir as input | Output path stem |
| `--quiet` | off | Suppress status output |
| `--json` | off | Print output paths as JSON to stdout |

**Supported Markdown:** ATX headings, bold, italic, inline code, fenced code blocks, ordered/unordered lists, blockquotes.

**JSON output schema:**
```json
{
  "input": "report.md",
  "outputs": {
    "pdf": "report.pdf",
    "docx": "report.docx",
    "html": "report.html"
  }
}
```

---

## Requirements

- Python 3.11+ (managed automatically by `uv`)
- No external API keys or accounts

---

## Architecture

Each script is a **self-contained PEP 723 file** that can be run with `uv run` standalone, and also a **module in the `tools` package** that exposes a Typer `app` object wired to an entry point by `pyproject.toml`. Both paths work independently — the PEP 723 headers are ignored by the installed package, and the `pyproject.toml` is ignored by standalone `uv run`.

`cli.py` inserts the project root onto `sys.path` at import time so that `from tools.*` works in both standalone and installed contexts.

```
Useful Python Tools/
├── tools/
│   ├── __init__.py              # makes tools/ an importable package
│   ├── cli.py                   # py-tools interactive launcher
│   ├── edgar_downloader.py      # sec-download entry point
│   ├── convert_to_text.py       # sec-convert entry point
│   ├── stock_downloader.py      # stock-download entry point
│   ├── crypto_downloader.py     # crypto-download entry point
│   └── md_converter.py          # md-convert entry point
├── pyproject.toml               # build config + entry points
├── requirements.txt             # pip fallback
├── .gitignore
└── README.md
```

---

## Roadmap

- [ ] `sec-convert`: rowspan support for merged table cells
- [ ] `md-convert`: Markdown table rendering in DOCX output
- [ ] `md-convert`: `--toc` flag to control PDF table-of-contents depth
