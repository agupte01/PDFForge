# PDFForge — Bug-fix report & upgrade plan

_Last updated 2026-11-29_

## Part 1 — Bugs fixed in this pass

Each fix is covered by a regression test in `tests/`. 11 of the core tests fail on the previous code and pass now.

| # | Area | Bug | Impact | Fix |
|---|------|-----|--------|-----|
| 1 | `utils/worker.py` | `WorkerManager` dropped its `QThread` reference when the result arrived, while the thread was still running | **App abort** ("QThread: Destroyed while thread is still running") after an operation finished | Keep thread and worker alive until `QThread.finished`; track `_live` pairs; explicit `_running` flag |
| 2 | `ui/widgets/page_thumbnail.py` | Second PDF load called methods on a `deleteLater`'d thread; a still-rendering thread was replaced and destroyed | Crash or `RuntimeError` when opening another file in Edit | Rewritten grid: non-blocking stop, generation IDs ignore stale results, threads released on finish |
| 3 | Edit grid | After a delete, the original page index was used as the list position | Wrong page highlighted or deleted, or `IndexError` | Pages keyed by original index in a dict, not a list position |
| 4 | Edit view | Undo reloaded every page but kept earlier deletions in the op list; Redo did nothing | Saved PDF didn't match the screen | Grid snapshot `(order, rotations)` is the single source of truth; real undo/redo; rotation now shown in thumbnails |
| 5 | Edit grid | `QPixmap` created on a worker thread; whole PDF rasterised at once | Undefined behaviour; high memory use on large PDFs | Emits `QImage` and converts on the GUI thread; renders 8 pages at a time |
| 6 | `core/pdf_compress.py` | `page.images` returns raw streams, which have no `as_pil_image()`. Every image was silently skipped | **Levels 1–4 never compressed images** | Use `pikepdf.PdfImage`; set the colour space and bit depth; only replace an image when the new one is smaller; shared images handled once |
| 7 | `core/pdf_analyzer.py` | Analyzing a password-protected PDF raised `FileNotDecryptedError` | "Unexpected error" dialog | Try an empty password; otherwise return a "locked" result |
| 8 | Analyzer | Owner-password-only PDFs skipped text detection | "Has Text" was always wrong for them | Read text once the empty password unlocks the file |
| 9 | Metadata cleaner | XMP keys used a leading slash (`/dc:title`), so nothing matched. pikepdf also re-stamped Producer and MetadataDate. Docinfo dates were never removed | **Privacy feature didn't remove the title or producer** | Correct qualified names; `set_pikepdf_as_editor=False, update_docinfo=False`; clear docinfo dates |
| 10 | `core/pdf_security.py` | "Allow modify" unchecked still left `modify_other=True` (pikepdf's default) | Encrypted PDFs could still be edited | Set `modify_other` from `allow_modify` |
| 11 | Page numbers / watermark | Overlay placed relative to (0,0), ignoring the crop-box origin and `/Rotate` | Numbers or watermark invisible on cropped pages, sideways on rotated pages | `transfer_rotation_to_content()` + `merge_transformed_page(translate(x0, y0))` |
| 12 | Page numbers / watermark | Edited pages still owned by the reader (deprecated, and removed in pypdf 7) | Will break when pypdf is upgraded | `PdfWriter(clone_from=reader)` |
| 13 | Cancellation | Tool code wrapped "cancelled" in `CompressError` etc.; batch caught it per task and moved on | Cancel showed an error, and batch kept going | New `OperationCancelled`; core re-raises `PDFForgeError` untouched; batch stops and marks the task `cancelled` |
| 14 | Batch view | Removing a file from the list didn't rebuild the queue; a typed output dir was ignored until Browse; inputs with the same file name overwrote each other | Removed files still processed; outputs written to the wrong folder or lost | Queue rebuilt on list change and on Run; output dir validated; `_out_path` de-duplicates names |
| 15 | All views | Output field only auto-filled when empty | Output for file B was silently named after file A | `set_auto_output()` replaces the old suggestion but keeps a path the user typed |
| 16 | Convert | Images→PDF default output was the bare name `images_to_pdf.pdf` | Written to the process folder (`/` when launched as an .app) | Absolute path next to the first image |
| 17 | Main window | Close and theme toggle saved the settings loaded at startup | Recent files from the session were erased | Reload the settings before saving |
| 18 | Main window | Closing during an operation destroyed a live thread | Crash, or a half-written output file | Confirm, cancel, then wait |
| 19 | Progress overlay | Sized only from the main window's `resizeEvent` | Overlay was the wrong size after a splitter drag or settings toggle | Event filter on its parent; Cancel button disables itself and shows "Cancelling…" |
| 20 | Regex | The date pattern `\w+ \d{1,2}, \d{4}` matched text like "Total 5, 2024" | False positives | Month names required; ISO dates added |
| 21 | Config | `QSettings` returns a string for a one-item list on INI back ends; corrupt numbers crashed loading | Startup crash on Linux/Windows | Values are normalised and coerced |
| 22 | Theme | QSS used `system-ui` / `sans-serif` | Slow font-alias lookup at every launch | Removed |

**How to run the tests:** `pip install -r requirements-dev.txt`, then from `src/`: `QT_QPA_PLATFORM=offscreen python3 -m pytest tests -q`.

---

## Part 2 — Upgrade plan

Priorities: **P0** = do before any new features · **P1** = next release · **P2** = later.

### Phase 0 — Foundations (P0) — ✅ done except item 1b

1. ✅ Extended the existing `.gitignore` (`.claude/settings.local.json`, `.Rhistory`) and stopped tracking the personal Claude settings file.
   1b. ⏳ **Your decision:** retire the untracked duplicate copy at `~/SFU/PDFForge` (it still holds the docs `TECHNICAL_REPORT.md`, `COMPACT_README.md` and the `.docx`). Move what you want to keep into this repo, then delete it.
2. ✅ Added `pyproject.toml`: tested minimum versions, a `pdfforge` launcher, `[ocr]` and `[dev]` extras, and pytest and ruff settings. The version now comes from one place, `utils.__version__` (1.1.0). `requirements*.txt` mirror it.
3. ✅ A Python 3.12 venv installs and launches cleanly. The README documents poppler and tesseract.
4. ✅ `.github/workflows/ci.yml` runs ruff, then pytest on Ubuntu (Python 3.9 and 3.12) and macOS (3.12), installing poppler and tesseract on each.
5. ✅ A rotating log file (`utils/logging_setup.py`) in the platform's log folder, plus start/finish/failure lines for every operation.
6. ✅ Tests went from 23 to 46. New: convert in both directions, text extraction including scanned detection, real OCR, and an end-to-end test for every view. A `conftest.py` sends QSettings to a temp file so tests never touch real preferences.

**Bugs found while doing Phase 0** (fixed):

| Bug | Impact |
|---|---|
| `cryptography` missing from dependencies; pypdf needs it for AES | On a clean install, every pypdf-based tool failed on AES-encrypted PDFs |
| Compress view passed a string to `get_file_size_str` when estimating size | **The Compress tool crashed on every file drop and its button never enabled.** The tool could not be used from the UI. |
| Text Extract preview worker had no Python reference, and its thread was replaced while running | The preview never appeared; dropping a second file could abort the app |
| pikepdf 10 deprecates `Page.images` | Will break compression on a future pikepdf; now uses `get_images()` (also finds images nested in form XObjects) |
| 50 lint findings (42 unused imports, one-line `if`s, an ambiguous `l`) | Cleaned up; `ruff check` passes |

### Phase 1 — Correctness and robustness (P0/P1, ~2 weeks)

Known issues that remain after this pass:

| Priority | Item |
|---|---|
| P0 | **Atomic output writes.** Write to `out.pdf.part`, then `os.replace`. A cancel or crash must never leave a corrupt file, or truncate the user's file when output = input. Also refuse output = input for pypdf-based tools, or confirm it explicitly. |
| P0 | **Overwrite confirmation** when the output file already exists. Today every tool overwrites silently. |
| P0 | **One password flow for encrypted inputs.** Today only Security handles them; the other tools reject them. Ask for the password once, then pass it through `*Input.password`. |
| P1 | **Merge** uses `add_page` and drops bookmarks, links and form fields. Switch to `PdfWriter.append()`, which keeps outlines, and add an option to make one bookmark per source file. |
| P1 | **PDF → images** loads every page into memory. Render one page at a time (`first_page`/`last_page` or `output_folder` + `paths_only`), and make it cancellable. |
| P1 | **Images → PDF** ignores EXIF orientation (phone photos come out sideways), never closes images, and assumes 96 DPI for "Auto". Use `ImageOps.exif_transpose` and the image's DPI metadata. |
| P1 | **Compression** has no downsampling, so "Screen" only re-encodes JPEGs. Add a target DPI per preset (72 / 150 / 220 / 300), remove unused objects, and add an optional linearize ("fast web view"). |
| P1 | **OCR** outputs only `.txt`. Add a **searchable PDF** output (`pytesseract.image_to_pdf_or_hocr` merged under the page images). Check that the tesseract binary and language packs are installed (`pytesseract.get_languages()`); today only the Python packages are checked. Render per page. |
| P1 | **Watermark fonts.** The picker lists every system font, but reportlab only knows the base 14 fonts, so the watermark silently falls back to Helvetica. Register the chosen TTF through its file path, or limit the list. |
| P1 | **Cancel everywhere.** Only Batch and OCR pass `cancellable=True`. Enable it for all long operations. Single-file views show a cancel as an "Error" dialog, so make it a quiet status message instead. |
| P1 | **Batch thread safety.** The GUI reads `task.status` while the worker changes it. Emit a `task_status(index, status, error)` signal instead. |
| P1 | **Security:** allow owner-password-only encryption (restrict editing, open freely). The UI requires a user password today. |
| P2 | Page numbers: decide what `skip_first` means (is the second page numbered 1 or 2?) and how "n / total" counts. Add Roman numerals and a page range. |
| P2 | Validator: accept a `%PDF` header within the first 1 KB (allowed by the spec). |

### Phase 2 — UX and design system (P1, ~2–3 weeks)

1. **Theme tokens.** The UI has 84 inline `setStyleSheet` calls with hard-coded dark colours (for example `#f1f5f9` file names), so light mode breaks in places. Move every colour to `theme.py` tokens and use object names or dynamic properties instead.
2. **Edit view:** drag to reorder (the `reorder_requested` signal exists but is never connected), Delete and ⌘Z/⇧⌘Z shortcuts, a larger preview on double-click, and inserting pages from another PDF.
3. **After success:** "Open file" and "Show in Finder" buttons instead of a modal `QMessageBox`, plus a non-blocking toast.
4. **Remember settings per tool.** `AppConfig` already has `compress_level`, `convert_dpi` and so on, but no view reads or writes them. Also remember the last input and output folders in dialogs (the fields exist but are unused).
5. **Global drop.** Drop a PDF anywhere in the window, then pick a tool. Recent files should remember which tool opened them.
6. **Accessibility:** accessible names on icon-only buttons, a visible focus ring, and tab order.

### Phase 3 — New features (P2, pick by demand)

| Feature | Suggested approach |
|---|---|
| Real redaction (removes content, not just a black box) | PyMuPDF `add_redact_annot` + `apply_redactions` |
| Digital signatures and signature validation | pyHanko |
| Fill and flatten forms | pypdf form API |
| Compare two PDFs (text and visual diff) | Text diff + per-page image diff |
| Crop, N-up, extract images, edit bookmarks | pypdf / pikepdf |
| PDF/A conversion and validation | Ghostscript or veraPDF (external) |
| Office → PDF | LibreOffice `--headless --convert-to pdf` when installed |
| **CLI** (`pdfforge compress in.pdf -l 2`) | Easy: `core/` is already Qt-free |
| Batch pipelines (chain operations, watch folders) | Generalise `BatchTask` into a list of steps |

### Phase 4 — Architecture (P1/P2)

1. **One tool registry.** Adding a tool means editing `VIEW_KEYS`, `VIEW_CLASSES`, the sidebar lists, batch `OPERATIONS` and `_dispatch`. Replace these with one `Tool` descriptor (key, icon, label, view class, core function, batch adapter) that the sidebar, stack, shortcuts and batch all read.
2. **Base view class.** All 13 views repeat drop-zone, output-field, error-label and worker wiring. Moving this into `BaseToolView` removes roughly 30% of the UI code.
3. **Rendering engine.** Poppler (via pdf2image) is an external binary spawned for every render. PyMuPDF is faster and needs no binary, **but it is AGPL**. Choose it only if the licence is acceptable; otherwise bundle poppler.
4. Typed per-tool settings dataclasses shared by the views, batch and the CLI.
5. i18n: wrap user-facing strings in `tr()`.

### Phase 5 — Packaging and release (P1, ~1 week)

1. Build a macOS `.app` with PyInstaller or Briefcase, **bundling poppler and tesseract** so users don't need Homebrew.
2. Code signing and notarization; a DMG.
3. A Windows installer (Inno Setup), with the same bundled binaries.
4. An "Export diagnostics" item in the Help menu (log file + versions).
5. Update `README.md`, `COMPACT_README.md` and `TECHNICAL_REPORT.md` to match this plan and the fixes above.

### Suggested order

~~Phase 0~~ → Phase 1 P0 items → Phase 5 (a shippable 1.1) → Phase 2 → Phase 1 P1 → Phase 4 → Phase 3.
