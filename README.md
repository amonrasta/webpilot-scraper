# WebPilot Multi-Browser Scraper

Bulk product description extractor using parallel Firefox instances and [WebPilot AI](https://www.webpilot.ai). Reads product data from Excel, searches WebPilot for each product, cleans the HTML output via the HTMLWasher API, and saves formatted HTML files ready for deployment.

## How It Works

1. Reads `sku`, `brand`, and `model` from an Excel file
2. Launches multiple Firefox instances in parallel (configurable workers)
3. Searches WebPilot AI for each product using the prompt:
   > *"Answering in English, please provide a complete, exhaustive product description that includes features, specifications, and any other descriptive information you can find on the {sku} {brand} {model}."*
4. Extracts the response HTML from the page
5. Cleans and formats the HTML via [HTMLWasher API](https://www.htmlwasher.com)
6. Saves styled HTML files to the output directory

## Requirements

- Python 3.8+
- Firefox browser installed
- See `requirements.txt`

## Installation

```bash
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Input Format

Excel file with columns: `sku`, `brand`, `model`

| sku | brand | model |
|-----|-------|-------|
| AVA55010MTS | Andrew commscope | 10-meter piece of AVA5-50FX cable |
| MRF45D | cobra | vhf radio |

## Usage

### Main scraper (Firefox, multi-threaded)

```bash
python webpilot_from_xlsx.py
```

**With arguments:**
```bash
python webpilot_from_xlsx.py [excel_file] [output_dir] [wait_time] [num_workers]
```

| Argument | Default | Description |
|----------|---------|-------------|
| `excel_file` | `last.xlsx` | Path to input Excel file |
| `output_dir` | `output_html` | Directory for output HTML files |
| `wait_time` | `10` | Seconds to wait for WebPilot response |
| `num_workers` | `3` | Number of parallel Firefox instances |

**Examples:**
```bash
# Use custom input file with 5 workers
python webpilot_from_xlsx.py products.xlsx output/ 15 5

# Single worker, longer wait
python webpilot_from_xlsx.py last.xlsx output_html 20 1
```

### Alternative scraper (Chrome, pytest-based)

```bash
pytest multiple6.py -v -n 3
```

Requires `pytest-xdist` (included in requirements.txt). Uses Chrome instead of Firefox.

## Output

HTML files saved to `output_html/` with filename `{model}.HTML`. Each file includes:

- **Why We Like It So Much** — main product description
- **KEY POINTS** — benefits, comparisons, compatibility, installation sections
- Styled via `styles.css` (Oswald headings, Calibri body, branded blue `#11597B`)

Example output structure:
```
output_html/
├── styles.css
├── AVA55010MTS.HTML
├── FSJ150A1000.HTML
├── MRF45D.HTML
└── ...
```

## Features

- **Parallel processing** — configurable number of Firefox workers
- **Staggered initialization** — 3-second delay between workers to avoid detection
- **User agent rotation** — cycles through 5 different browser signatures
- **Retry logic** — re-scrapes if output is too small (< 1000 chars)
- **HTML cleaning** — strips ads, scripts, nav elements via HTMLWasher API
- **CSS styling** — professional formatting applied to all output files
- **Graceful error handling** — continues on individual product failures

## File Reference

| File | Purpose |
|------|---------|
| `webpilot_from_xlsx.py` | Main production scraper (Firefox, threading) |
| `multiple6.py` | Alternative scraper (Chrome, pytest) |
| `last.xlsx` | Sample input with 7 products |
| `products.json` | Product metadata reference |
| `styles.css` | Stylesheet for output HTML files |
| `webpilot-scraper-subs.md` | Sub-agent pipeline specification |

## Notes

- WebPilot AI requires a browser session — headless mode may not work
- The HTMLWasher API (`htmlwasher.com`) is used for HTML cleanup; if unavailable, raw HTML is saved
- Firefox and GeckoDriver are auto-managed via `webdriver-manager`
- Chrome and ChromeDriver are auto-managed for `multiple6.py`
