# PDFForge
Cross-platform desktop app for PDF manipulation — merge, split, compress, OCR, watermark, security, page editing, and more. Python + PyQt6, runs entirely offline.

## Requirements

- Python 3.9 or newer
- **poppler**, for page thumbnails, PDF → image conversion and OCR
- **tesseract**, for OCR only (plus a language pack for each OCR language you want)

macOS:

```bash
brew install poppler tesseract
```

Debian/Ubuntu:

```bash
sudo apt install poppler-utils tesseract-ocr
```

## Install and run

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[ocr]"
```

```bash
.venv/bin/pdfforge
```

You can also run it without installing: `cd src && python3 main.py` (after `pip install -r requirements.txt`).

## Development

```bash
.venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/ruff check
```

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

The tests run headless. They create their own PDFs and use a temporary settings file, so they never touch your real preferences. The OCR and conversion tests are skipped if tesseract or poppler isn't installed. CI (`.github/workflows/ci.yml`) runs lint plus the tests on Ubuntu (Python 3.9 and 3.12) and macOS (Python 3.12).

## Project layout

| Path | Contents |
|---|---|
| `src/core/` | One module per tool. No Qt imports, so it can be tested and scripted on its own. |
| `src/ui/` | PyQt6 window, one view per tool, shared widgets |
| `src/utils/` | Background worker, config, validation, theme, logging; `__version__` lives in `utils/__init__.py` |
| `src/tests/` | pytest suite (core, Qt widgets, end-to-end views) |

## Logs

The app writes a rotating log file, useful to attach to bug reports:

- macOS: `~/Library/Logs/PDFForge/pdfforge.log`
- Windows: `%LOCALAPPDATA%\PDFForge\Logs\pdfforge.log`
- Linux: `~/.local/state/pdfforge/pdfforge.log`

## Roadmap

See [UPGRADE_PLAN.md](UPGRADE_PLAN.md).
