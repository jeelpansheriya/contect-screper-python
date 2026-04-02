# Business Data Scraper

A production-ready Python scraper project for collecting business listing data from:

- Google Search
- Google Local/Maps result pages
- JustDial

The project supports CLI usage, interactive prompts, and a starter REST API.

## Features

- Multi-source scraping (`google`, `googlemaps`, `justdial`, `all`)
- Export to CSV, JSON, and Excel
- Interactive mode and CLI mode
- Starter FastAPI endpoint for programmatic access
- Retry/backoff and request delay support
- CI test workflow via GitHub Actions

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Run CLI

```bash
python main.py -q "restaurants" -l "Mumbai" -s all -p 3 -f csv
```

### 3. Run API (optional)

```bash
uvicorn api:app --reload
```

Open docs at `http://127.0.0.1:8000/docs`.

## CLI Options

| Flag | Description | Default |
|------|-------------|---------|
| `-q`, `--query` | Search keyword | interactive |
| `-l`, `--location` | City/area | `""` |
| `-s`, `--source` | `google`, `googlemaps`, `justdial`, `all` | `all` |
| `-p`, `--pages` | Pages per source | `10` |
| `-f`, `--format` | `csv`, `json`, `excel` | `csv` |
| `-v`, `--verbose` | Debug logging | off |

## API Usage

### Health check

```bash
curl http://127.0.0.1:8000/health
```

### Scrape endpoint

```bash
curl -X POST http://127.0.0.1:8000/scrape \
  -H "Content-Type: application/json" \
  -d '{
    "query": "restaurants",
    "location": "Ahmedabad",
    "sources": ["justdial"],
    "pages": 2,
    "output_format": "csv"
  }'
```

## Development

Run tests locally:

```bash
pytest -q
```

## Repository Hygiene

- Generated files in `output/` are ignored
- Python cache files are ignored
- CI runs tests on every push and PR

## Responsible Use

- Respect website Terms of Service and robots directives
- Keep delays enabled to reduce request pressure
- Use this project only for lawful and ethical data collection

