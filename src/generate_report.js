const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  Header, Footer, AlignmentType, HeadingLevel, BorderStyle, WidthType,
  ShadingType, VerticalAlign, PageNumber, PageBreak, LevelFormat,
  TableOfContents, ExternalHyperlink
} = require('/opt/homebrew/lib/node_modules/docx');
const fs = require('fs');

// ── Colour palette ──────────────────────────────────────────────────────────
const ACCENT   = "4F2D8A";   // deep purple (brand)
const ACCENT2  = "7C3AED";   // medium purple (subheadings)
const SLATE    = "334155";   // body text
const MUTED    = "64748B";   // captions / muted text
const WHITE    = "FFFFFF";
const LIGHT_BG = "F5F3FF";   // very pale purple tint for alternating rows
const MID_BG   = "EDE9FE";   // light purple for table headers
const BORDER_C = "D1C4E9";   // table border colour
const CODE_BG  = "F1F5F9";   // code snippet background
const CODE_FG  = "1E3A5F";   // code text colour

// ── Helpers ─────────────────────────────────────────────────────────────────

const border = (color = BORDER_C) => ({ style: BorderStyle.SINGLE, size: 1, color });
const allBorders = (color = BORDER_C) => ({ top: border(color), bottom: border(color), left: border(color), right: border(color) });

function h(level, text, opts = {}) {
  const sizes  = { 1: 40, 2: 32, 3: 28, 4: 24 };
  const colors = { 1: ACCENT, 2: ACCENT, 3: ACCENT2, 4: SLATE };
  return new Paragraph({
    heading: level === 1 ? HeadingLevel.HEADING_1
           : level === 2 ? HeadingLevel.HEADING_2
           : level === 3 ? HeadingLevel.HEADING_3
                         : HeadingLevel.HEADING_4,
    spacing: { before: level <= 2 ? 360 : 240, after: 120 },
    pageBreakBefore: opts.pageBreak || false,
    children: [new TextRun({
      text,
      bold: true,
      size: sizes[level],
      color: colors[level],
      font: "Arial",
    })]
  });
}

function p(text, opts = {}) {
  return new Paragraph({
    alignment: opts.center ? AlignmentType.CENTER : AlignmentType.JUSTIFIED,
    spacing: { before: 0, after: 160 },
    children: [new TextRun({
      text,
      size: opts.size || 24,
      color: opts.color || SLATE,
      font: "Arial",
      bold: opts.bold || false,
      italics: opts.italic || false,
    })]
  });
}

// Rich paragraph: pass array of {text, bold, italic, color, size} objects
function rp(runs, opts = {}) {
  return new Paragraph({
    alignment: opts.center ? AlignmentType.CENTER : AlignmentType.JUSTIFIED,
    spacing: { before: 0, after: 160 },
    children: runs.map(r => new TextRun({
      text: r.text,
      bold: r.bold || false,
      italics: r.italic || false,
      size: r.size || 24,
      color: r.color || SLATE,
      font: "Arial",
    }))
  });
}

function code(text) {
  // Renders a monospace code snippet paragraph
  return new Paragraph({
    spacing: { before: 60, after: 60 },
    shading: { fill: CODE_BG, type: ShadingType.CLEAR },
    indent: { left: 360 },
    children: [new TextRun({
      text,
      font: "Courier New",
      size: 20,
      color: CODE_FG,
    })]
  });
}

function spacer(n = 1) {
  return Array.from({ length: n }, () => new Paragraph({
    spacing: { before: 0, after: 0 },
    children: [new TextRun({ text: "" })]
  }));
}

function bullet(text, level = 0, opts = {}) {
  return new Paragraph({
    numbering: { reference: "bullets", level },
    spacing: { before: 60, after: 60 },
    children: [new TextRun({
      text,
      size: 24,
      color: opts.color || SLATE,
      font: "Arial",
      bold: opts.bold || false,
    })]
  });
}

function numberedItem(text, level = 0) {
  return new Paragraph({
    numbering: { reference: "numbers", level },
    spacing: { before: 60, after: 60 },
    children: [new TextRun({ text, size: 24, color: SLATE, font: "Arial" })]
  });
}

// Table header row (purple background)
function thRow(cells, widths) {
  return new TableRow({
    tableHeader: true,
    children: cells.map((c, i) => new TableCell({
      borders: allBorders(ACCENT),
      width: { size: widths[i], type: WidthType.DXA },
      shading: { fill: MID_BG, type: ShadingType.CLEAR },
      margins: { top: 100, bottom: 100, left: 120, right: 120 },
      verticalAlign: VerticalAlign.CENTER,
      children: [new Paragraph({ children: [new TextRun({ text: c, bold: true, size: 22, color: ACCENT, font: "Arial" })] })]
    }))
  });
}

// Table data row (alternating shading)
function tdRow(cells, widths, alt = false) {
  return new TableRow({
    children: cells.map((c, i) => new TableCell({
      borders: allBorders(BORDER_C),
      width: { size: widths[i], type: WidthType.DXA },
      shading: { fill: alt ? LIGHT_BG : WHITE, type: ShadingType.CLEAR },
      margins: { top: 80, bottom: 80, left: 120, right: 120 },
      children: [new Paragraph({ children: [new TextRun({ text: c, size: 22, color: SLATE, font: "Arial" })] })]
    }))
  });
}

function makeTable(headers, rows, widths, totalWidth) {
  return new Table({
    width: { size: totalWidth || widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
    columnWidths: widths,
    rows: [
      thRow(headers, widths),
      ...rows.map((r, i) => tdRow(r, widths, i % 2 === 1))
    ]
  });
}

function caption(text) {
  return new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 60, after: 200 },
    children: [new TextRun({ text, size: 20, color: MUTED, font: "Arial", italics: true })]
  });
}

function divider() {
  return new Paragraph({
    spacing: { before: 200, after: 200 },
    border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: MID_BG } },
    children: [new TextRun({ text: "" })]
  });
}

// ── Document assembly ────────────────────────────────────────────────────────

const CONTENT_W = 9360; // US Letter 1" margins

const children = [

  // ═══════════════════════════════════════════════════════════════════════════
  // TITLE PAGE
  // ═══════════════════════════════════════════════════════════════════════════
  ...spacer(4),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 120 },
    children: [new TextRun({ text: "PDFForge", bold: true, size: 72, color: ACCENT, font: "Arial" })]
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 480 },
    children: [new TextRun({ text: "Technical Research Report", size: 36, color: ACCENT2, font: "Arial", italics: true })]
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 120 },
    children: [new TextRun({ text: "A Fully Offline Desktop PDF Toolkit", bold: true, size: 28, color: SLATE, font: "Arial" })]
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 120 },
    children: [new TextRun({ text: "Built with Python 3.11  \u00B7  PyQt6  \u00B7  pypdf  \u00B7  pikepdf  \u00B7  reportlab", size: 24, color: MUTED, font: "Arial" })]
  }),
  ...spacer(3),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 80 },
    children: [new TextRun({ text: "Version 1.0.0", size: 22, color: MUTED, font: "Arial" })]
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 80 },
    children: [new TextRun({ text: "April 2026", size: 22, color: MUTED, font: "Arial" })]
  }),
  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // ABSTRACT
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "Abstract"),
  p("PDFForge is a production-grade, fully offline desktop PDF toolkit implemented in Python 3.11 using the PyQt6 framework. The application provides 13 distinct document-processing operations \u2014 spanning file manipulation, content extraction, visual annotation, access control, and batch automation \u2014 through a polished, dark-mode graphical interface. Every processing operation executes on a dedicated background thread using Qt\u2019s QObject.moveToThread worker pattern, ensuring the interface remains responsive during computationally intensive tasks."),
  p("The system enforces a strict architectural boundary between its processing core (zero Qt imports) and its presentation layer, enabling each core module to be tested independently without instantiating a QApplication. A universal OperationResult dataclass serves as the single return type for all 14 core functions, allowing the UI layer to apply consistent result-display logic regardless of which tool produced the output."),
  p("This report provides a comprehensive technical account of the system: its layered architecture, threading model, signal-based inter-process communication, design patterns, all classes and data structures, algorithms, library dependencies, design constraints, and implementation trade-offs. The document is intended as a complete technical reference for understanding, extending, or evaluating the PDFForge codebase."),
  new Paragraph({ children: [new PageBreak()] }),

  // TABLE OF CONTENTS
  h(1, "Table of Contents"),
  new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-3" }),
  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 1. INTRODUCTION
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "1. Introduction", { pageBreak: false }),

  h(2, "1.1 Project Background"),
  p("PDF (Portable Document Format) is the dominant standard for document interchange across academic, legal, commercial, and government contexts. End users routinely need to manipulate PDFs \u2014 combining documents, extracting content, protecting files with encryption, or reducing file sizes for email \u2014 but most capable tools are either cloud-based services (iLovePDF, Smallpdf) that require file uploads, or expensive proprietary software (Adobe Acrobat) with steep licensing costs. Free desktop alternatives tend to be narrow in scope, inconsistently maintained, or lacking a coherent user experience."),
  p("PDFForge was designed to fill this gap: a fully local, free, and feature-complete desktop PDF toolkit that treats privacy as a first principle. No file ever leaves the user\u2019s machine."),

  h(2, "1.2 Objectives"),
  bullet("Deliver 13 PDF operations in a single coherent application with a unified dark-mode UI."),
  bullet("Keep all processing entirely offline \u2014 zero external API calls, no telemetry."),
  bullet("Maintain UI responsiveness at all times via a threaded worker architecture."),
  bullet("Enforce a clean separation between processing logic and presentation logic to ensure testability."),
  bullet("Degrade gracefully when optional dependencies (Tesseract, pdf2image) are absent."),
  bullet("Persist user preferences across sessions using the platform\u2019s native settings store."),

  h(2, "1.3 Scope"),
  p("The application covers the following tool categories:"),
  ...spacer(1),
  makeTable(
    ["Category", "Tools"],
    [
      ["Document Manipulation", "Merge, Split, Compress, Convert (PDF\u21C4Image), Edit Pages"],
      ["Visual Annotation",     "Watermark (text + image), Page Number Stamping"],
      ["Access Control",        "AES-256/128 Encryption, Decryption"],
      ["Content Extraction",    "Text Extraction, OCR (Tesseract), Regex Pattern Extraction"],
      ["Analysis & Metadata",   "File Analyzer, Metadata Cleaner"],
      ["Automation",            "Batch Queue Processing"],
    ],
    [3000, 6360], CONTENT_W
  ),
  caption("Table 1.1 \u2014 Tool categories and covered operations"),
  ...spacer(1),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 2. SYSTEM ARCHITECTURE
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "2. System Architecture"),

  h(2, "2.1 Layered Architecture"),
  p("PDFForge is organized into three distinct layers with enforced dependency direction:"),
  ...spacer(1),
  makeTable(
    ["Layer", "Location", "Responsibility", "Qt Imports"],
    [
      ["Core",         "core/",  "All PDF processing logic. Pure Python, zero Qt.",          "None"],
      ["Utilities",    "utils/", "Shared infrastructure: config, exceptions, theme, worker.", "Selective"],
      ["Presentation", "ui/",    "PyQt6 views, widgets, and the main window.",                "Full"],
    ],
    [2000, 1500, 4360, 1500], CONTENT_W
  ),
  caption("Table 2.1 \u2014 Three-layer architecture with dependency direction"),
  ...spacer(1),
  p("The dependency rule is strict: ui/ imports from core/ and utils/; core/ imports only from utils/ (validators, exceptions); nothing imports from ui/. This means every core function can be invoked from a test, a script, or a CLI tool without ever starting a QApplication."),

  h(2, "2.2 Threading Model"),
  p("Every user-initiated PDF operation executes on a background QThread. The threading infrastructure lives entirely in utils/worker.py and is built around the QObject.moveToThread pattern, which the Qt documentation explicitly recommends over the alternative of subclassing QThread."),
  p("The lifecycle of a single operation:"),
  numberedItem("The view assembles a typed input dataclass (e.g. MergeInput) and calls WorkerManager.start(func, inputs)."),
  numberedItem("WorkerManager creates a PDFWorker(QObject) and a QThread, then calls worker.moveToThread(thread)."),
  numberedItem("thread.started is connected to worker.run(). The thread is started."),
  numberedItem("The core function runs on the background thread. It calls progress_cb(pct, msg) at each checkpoint."),
  numberedItem("PDFWorker._emit_progress() checks QThread.currentThread().isInterruptionRequested() before emitting progress. If interrupted, it raises PDFForgeError to propagate cancellation."),
  numberedItem("Signals (progress, finished, error) cross thread boundaries via Qt\u2019s automatic QueuedConnection mechanism \u2014 no explicit marshalling or mutexes are required."),
  numberedItem("On completion, finished or error is emitted. Both signals call thread.quit(). The thread\u2019s finished signal calls deleteLater() on both objects, releasing memory."),
  ...spacer(1),
  p("This design has a key correctness property: because the worker is moved to the background thread before being started, all signal emissions from the worker are automatically QueuedConnections to any slot connected on the main thread. Qt enqueues the signal delivery and processes it in the main event loop, so no slot ever executes concurrently with another slot."),

  h(2, "2.3 Signal-Based IPC"),
  p("PDFWorker defines three signals:"),
  ...spacer(1),
  makeTable(
    ["Signal", "Type", "Purpose"],
    [
      ["progress",  "pyqtSignal(int, str)",    "Reports percentage (0\u2013100) and a status message to the overlay."],
      ["finished",  "pyqtSignal(object)",       "Emits the OperationResult on successful completion."],
      ["error",     "pyqtSignal(str)",           "Emits a user-facing error message on any exception."],
    ],
    [2000, 2500, 4860], CONTENT_W
  ),
  caption("Table 2.2 \u2014 PDFWorker signal interface"),
  ...spacer(1),
  p("WorkerManager connects progress to the ProgressOverlay\u2019s update_progress slot, finished and error to cleanup handlers (_on_done / _on_error), and optionally to caller-supplied callbacks. The pattern allows any view to observe results without coupling to the worker\u2019s internals."),

  h(2, "2.4 Application Layout"),
  p("The top-level window (MainWindow) is divided into three horizontal regions managed by a QSplitter:"),
  bullet("NavSidebar (fixed width, outside the splitter) \u2014 tool navigation and recent files."),
  bullet("QStackedWidget (elastic, in the splitter) \u2014 holds all 13 view widgets. Only one is visible at a time."),
  bullet("SettingsPanel (fixed 220 px, in the splitter) \u2014 metadata display and operation results."),
  p("The ProgressOverlay is a child widget of the QStackedWidget, raised to the front during operations so it covers only the content area and not the sidebar or settings panel."),

  h(2, "2.5 Data Flow"),
  p("A representative data flow for the Merge operation:"),
  code("User drops files \u2192 MergeView._on_file_dropped() \u2192 DraggableFileList populated"),
  code("User clicks Merge  \u2192 MergeView._run() \u2192 assembles MergeInput"),
  code("WorkerManager.start(merge_pdfs, inputs) \u2192 PDFWorker.run() on QThread"),
  code("merge_pdfs() calls progress_cb \u2192 worker.progress \u2192 ProgressOverlay.update_progress()"),
  code("merge_pdfs() returns OperationResult \u2192 worker.finished \u2192 MergeView._on_done()"),
  code("_on_done() calls settings_panel.update_with_result(result)"),
  ...spacer(1),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 3. DESIGN PATTERNS
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "3. Design Patterns & Principles"),

  h(2, "3.1 Worker Pattern (Active Object)"),
  p("PDFWorker encapsulates a function call as an object that executes asynchronously. This is a variant of the Active Object pattern: the object has an interface (run()), executes on its own thread, and communicates results through signals rather than return values. WorkerManager acts as the Scheduler in the pattern, controlling when the object is activated and ensuring only one active worker exists at a time."),

  h(2, "3.2 Command Pattern (Operation Objects)"),
  p("Each page editing operation (ReorderOp, RotateOp, DeleteOp) is a lightweight command object that captures intent without executing it. Commands are accumulated in a list and applied in a single deferred pass by apply_edits(). This allows the UI to queue operations (undo, re-do, combine), and the core to apply all of them in one document read/write cycle rather than one per operation."),

  h(2, "3.3 Strategy Pattern (Dispatch by Mode)"),
  p("Several core modules use a strategy-like dispatch on an input field to select between implementations:"),
  bullet("ConvertInput.mode (\u2018pdf_to_images\u2019 | \u2018images_to_pdf\u2019) \u2192 dispatches to _pdf_to_images or _images_to_pdf."),
  bullet("SecurityInput.mode (\u2018encrypt\u2019 | \u2018decrypt\u2019) \u2192 dispatches to _encrypt or _decrypt."),
  bullet("WatermarkInput.mode (\u2018text\u2019 | \u2018image\u2019) \u2192 builds a different overlay buffer."),
  bullet("BatchTask.operation (string constant) \u2192 _dispatch() routes to the appropriate core function."),
  p("This keeps each implementation function focused on one responsibility and avoids deeply nested conditionals at call sites."),

  h(2, "3.4 Template Method (View Pattern)"),
  p("Every view widget follows the same structural template:"),
  numberedItem("Outer QVBoxLayout wrapping a QScrollArea (content region, vertically scrollable)."),
  numberedItem("Fixed-height bottom bar (64 px) outside the scroll area, containing the primary AccentButton."),
  numberedItem("_on_file_dropped(paths) handler that validates input, populates the UI, and calls ConfigManager.add_recent_file()."),
  numberedItem("_run() method that assembles an input dataclass and calls WorkerManager.start()."),
  numberedItem("_on_done(result) and _on_error(msg) slots that display results or errors."),
  p("This pattern was standardized after early views clipped content on smaller windows. The fixed action bar ensures the primary action is always reachable regardless of how far the user has scrolled."),

  h(2, "3.5 Observer Pattern (Qt Signals/Slots)"),
  p("Qt\u2019s signal/slot mechanism is the application\u2019s primary Observer implementation. NavSidebar.view_changed(str) notifies MainWindow when the user selects a tool. NavSidebar.recent_file_opened(Path) notifies MainWindow when a recent file is clicked. WorkerManager connects PDFWorker.progress to ProgressOverlay.update_progress. All these connections are made at construction time and released automatically when the objects are destroyed via Qt\u2019s QueuedConnection and object parent/child lifetime management."),

  h(2, "3.6 Facade Pattern (WorkerManager)"),
  p("WorkerManager presents a single start() method to views, hiding the complexity of creating QThread, moving the worker, wiring all required signals (started, finished, error, deleteLater), connecting the overlay, and handling double-start prevention. Views are entirely shielded from threading details."),

  h(2, "3.7 Null Object / Graceful Degradation"),
  p("The OCR tool implements graceful degradation via check_ocr_available(). If pytesseract or pdf2image are not importable, the function returns (False, install_hint) rather than raising. The OCRView calls this at construction time and disables its action button with an explanatory amber banner. The user can continue using all other 12 tools without any disruption. This is preferable to a hard ImportError that would crash the application at startup."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 4. CORE PROCESSING MODULES
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "4. Core Processing Modules"),

  h(2, "4.1 Universal Return Type: OperationResult"),
  p("All 14 core functions return exactly one OperationResult instance. This design decision eliminates the need for views to handle different result types per tool."),
  ...spacer(1),
  makeTable(
    ["Field", "Type", "Purpose"],
    [
      ["success",          "bool",          "True if the operation completed without error."],
      ["output_path",      "Optional[Path]","Single output file (merge, compress, watermark, etc.)."],
      ["output_paths",     "Optional[list]","Multiple output files (split, pdf-to-images)."],
      ["pages_count",      "int",           "Number of pages processed."],
      ["file_size_before", "int",           "Source file size in bytes (for compression reporting)."],
      ["file_size_after",  "int",           "Output file size in bytes."],
      ["message",          "str",           "Human-readable summary shown in the settings panel."],
      ["error",            "Optional[str]", "User-facing error message (set on failure)."],
      ["traceback_str",    "Optional[str]", "Full traceback for the error dialog detail view."],
      ["extra",            "dict",          "Tool-specific payload: OCR texts, regex matches, metadata, batch summaries."],
    ],
    [2500, 2200, 4660], CONTENT_W
  ),
  caption("Table 4.1 \u2014 OperationResult dataclass fields"),
  ...spacer(1),

  h(2, "4.2 PDF Merging (core/pdf_merge.py)"),
  p("Combines an ordered list of PDF files into a single output document."),
  rp([{text:"Algorithm: ", bold:true},{text:"Sequential page append. A single PdfWriter accumulates pages from each input PdfReader in order. All inputs are validated before any reading begins to avoid partial writes."}]),
  rp([{text:"Key class: ", bold:true},{text:"MergeInput(files: list, output: Path)"}]),
  rp([{text:"Constraints: ", bold:true},{text:"Minimum 2 input files. Encrypted files are rejected before processing. Output directory must exist and be writable."}]),
  rp([{text:"Progress: ", bold:true},{text:"88% spread evenly across files (proportional to file count), 92% for write, 100% done."}]),
  rp([{text:"Library: ", bold:true},{text:"pypdf (PdfReader, PdfWriter)"}]),

  h(2, "4.3 PDF Splitting (core/pdf_split.py)"),
  p("Divides a PDF into multiple smaller files via one of two strategies."),
  rp([{text:"Algorithm: ", bold:true},{text:"Range mode \u2014 validate_page_range() parses the range string into list[tuple[int,int]]; one PdfWriter per range slice. Every-N mode \u2014 sequential (start, end) pairs computed as range(0, total, n); each pair writes one output file."}]),
  rp([{text:"Key class: ", bold:true},{text:"SplitInput(file, output_dir, mode: Literal[\u2018range\u2019,\u2018every_n\u2019], range_str, every_n)"}]),
  rp([{text:"Naming: ", bold:true},{text:"Output files are named <stem>_p0001-p0012.pdf with zero-padded page numbers for correct filesystem sort order."}]),
  rp([{text:"Library: ", bold:true},{text:"pypdf"}]),

  h(2, "4.4 PDF Compression (core/pdf_compress.py)"),
  p("Reduces file size through two complementary techniques applied at configurable intensity levels."),
  rp([{text:"Algorithm: ", bold:true},{text:"(1) Image recompression: iterate every image object on every page via pikepdf\u2019s page.images dict; convert to PIL Image; re-encode as JPEG at QUALITY_MAP[level] into a BytesIO buffer; write back with filter=/DCTDecode. Images that cannot be decoded (soft masks, indexed palettes) are silently skipped. (2) Stream compression: pikepdf.save() with compress_streams=True, object_stream_mode=generate, recompress_flate=True applies DEFLATE compression to all non-image streams."}]),
  rp([{text:"Levels: ", bold:true},{text:"1=Screen(25%), 2=Ebook(45%), 3=Standard(65%), 4=Prepress(82%), 5=Lossless (stream only)."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pikepdf, Pillow"}]),

  h(2, "4.5 PDF Conversion (core/pdf_convert.py)"),
  p("Bidirectional conversion between PDF pages and raster images."),
  rp([{text:"pdf_to_images: ", bold:true},{text:"pdf2image.convert_from_path() renders each page to a PIL Image at the requested DPI. Supports PNG, JPEG, and TIFF output formats. Output filenames include zero-padded page numbers."}]),
  rp([{text:"images_to_pdf: ", bold:true},{text:"reportlab canvas.Canvas() creates a PDF page-by-page. For each image, aspect-ratio-preserving scaling places the image within the target page size (letterboxing). Page size options: A4, Letter, or Auto (image natural size at 96 DPI \u2192 points)."}]),
  rp([{text:"Aspect ratio algorithm: ", bold:true},{text:"img_aspect vs page_aspect comparison. If wider: constrain by width, centre vertically. If taller: constrain by height, centre horizontally."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pdf2image, Pillow, reportlab"}]),

  h(2, "4.6 PDF Page Editing (core/pdf_edit.py)"),
  p("Applies reorder, rotate, and delete operations in a single-pass document rebuild."),
  rp([{text:"Algorithm: ", bold:true},{text:"Operations are collected as a list of typed command objects (ReorderOp, RotateOp, DeleteOp) and applied in one pass: (1) ReorderOp establishes new_order list; (2) RotateOp accumulates angles modulo 360 per page in rotation_map dict; (3) DeleteOp populates delete_set. Final page list: [i for i in page_order if i not in delete_set]. Each surviving page is retrieved, optionally rotated with page.rotate(), and appended to a PdfWriter."}]),
  rp([{text:"Rotation accumulation: ", bold:true},{text:"rotation_map[idx] = (rotation_map.get(idx,0) + angle) % 360. Two 90\u00B0 rotations correctly produce 180\u00B0."}]),
  rp([{text:"Library: ", bold:true},{text:"pypdf"}]),

  h(2, "4.7 PDF Watermarking (core/pdf_watermark.py)"),
  p("Overlays text or image watermarks on every page using in-memory PDF buffers."),
  rp([{text:"Algorithm: ", bold:true},{text:"For each page: (1) generate a single-page PDF overlay in a BytesIO buffer using a reportlab Canvas sized to the page\u2019s mediabox dimensions; (2) wrap the buffer in a PdfReader; (3) call page.merge_page(wm_reader.pages[0]). This produces proper PDF layers rather than rasterising the page."}]),
  rp([{text:"Text watermarks: ", bold:true},{text:"Color hex \u2192 RGB float tuple \u2192 reportlab Color(r,g,b,alpha=opacity). POSITION_MAP encodes (x_frac, y_frac, rotation) for 10 positions including diagonal (45\u00B0)."}]),
  rp([{text:"Image watermarks: ", bold:true},{text:"PIL Image.split() extracts RGBA channels. Alpha channel scaled by opacity via Image.point(lambda x: int(x*opacity)). Result saved to a secondary BytesIO and passed to reportlab\u2019s ImageReader."}]),
  rp([{text:"Mixed-size docs: ", bold:true},{text:"A fresh overlay buffer is generated per page, sized to that page\u2019s mediabox, so position fractions are correct for portrait and landscape pages in the same document."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pypdf, reportlab, Pillow"}]),

  h(2, "4.8 PDF Security (core/pdf_security.py)"),
  p("Encrypts or decrypts PDFs using the PDF security handler specification."),
  rp([{text:"Encryption: ", bold:true},{text:"pikepdf.Encryption(owner, user, R, allow=Permissions). R=6 \u2192 AES-256; R=4 \u2192 AES-128. Permission flags: extract, modify_annotation, modify_assembly, modify_form, print_lowres, print_highres. If no owner password is supplied, the user password is used for both roles."}]),
  rp([{text:"Decryption: ", bold:true},{text:"pikepdf.open(path, password=...) decrypts in memory; pdf.save(output) without an encryption argument writes an unencrypted copy."}]),
  rp([{text:"Constraints: ", bold:true},{text:"At least one password required for encryption. Wrong-password errors (pikepdf.PasswordError) surface as SecurityError with a descriptive message."}]),
  rp([{text:"Library: ", bold:true},{text:"pikepdf"}]),

  h(2, "4.9 Page Number Stamping (core/pdf_page_numbers.py)"),
  p("Stamps formatted page number labels onto each page using the same overlay/merge technique as watermarking."),
  rp([{text:"Label formats: ", bold:true},{text:"\u201Cn\u201D (bare integer), \u201CPage n\u201D, \u201Cn / total\u201D (fraction). Total in fraction format accounts for start_number offset so the last printed number is always correct."}]),
  rp([{text:"Coordinate system: ", bold:true},{text:"POSITIONS dict maps name \u2192 (x_frac, y_frac, alignment). Y offset calculation: bottom positions add margin from y=0; top positions subtract (margin + font_size) from y=h to keep baseline clear of the edge."}]),
  rp([{text:"Cover page skip: ", bold:true},{text:"When skip_first=True, the first page is appended to the writer without an overlay, useful for title pages."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pypdf, reportlab"}]),

  h(2, "4.10 Text Extraction (core/pdf_text_extract.py)"),
  p("Extracts the embedded text layer from a PDF directly into a UTF-8 text file."),
  rp([{text:"Algorithm: ", bold:true},{text:"pypdf page.extract_text() reads content streams directly. No image processing. Fast for digitally created PDFs; produces no useful output for scanned documents."}]),
  rp([{text:"Scanned document heuristic: ", bold:true},{text:"total_chars < 20 across the full document \u2192 has_text=False, is_scanned=True. The result message includes a warning to use the OCR tool. The threshold of 20 characters was chosen to allow for documents with minimal text (e.g. page numbers only) without false positives."}]),
  rp([{text:"Preview function: ", bold:true},{text:"extract_text_preview(file, max_pages=3) reads up to 3 pages and returns (preview_text, has_text) without writing any files. Called by views on file drop for the settings panel."}]),
  rp([{text:"Library: ", bold:true},{text:"pypdf"}]),

  h(2, "4.11 OCR Processing (core/pdf_ocr.py)"),
  p("Performs optical character recognition on scanned PDFs using the Tesseract engine."),
  rp([{text:"Pipeline: ", bold:true},{text:"(1) check_ocr_available() verifies Python imports; (2) convert_from_path() rasterises each page to a PIL Image at the requested DPI; (3) pytesseract.image_to_string(img, lang=language_code) runs Tesseract; (4) pages assembled with optional headers and written to UTF-8 text file."}]),
  rp([{text:"DPI selection: ", bold:true},{text:"Default 300 DPI. At 300 DPI a standard A4 page is ~2480\u00D73508 pixels requiring ~25 MB as an RGB array. Higher DPI improves accuracy on small fonts but increases memory usage proportionally."}]),
  rp([{text:"Dependency check: ", bold:true},{text:"check_ocr_available() attempts import of pytesseract and pdf2image without executing any OCR. Returns (True, \u201C\u201D) or (False, install_hint_string). Called at view construction time so the UI can show an amber banner and disable the action button before the user wastes time configuring settings."}]),
  rp([{text:"Languages: ", bold:true},{text:"9 built-in (English, French, German, Spanish, Italian, Portuguese, Chinese Simplified, Japanese, Arabic). Extensible by adding entries to the LANGUAGES dict and installing the corresponding Tesseract data files."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pytesseract, pdf2image (poppler), Pillow"}]),

  h(2, "4.12 Regex Pattern Extraction (core/pdf_regex_extract.py)"),
  p("Scans the PDF\u2019s text layer for structured data using compiled regular expressions."),
  rp([{text:"Algorithm: ", bold:true},{text:"(1) Compile only selected patterns once before the page loop. (2) For each page, call page.extract_text() and run findall() with all compiled patterns. (3) Deduplicate by (pattern_name, value.lower()) key, keeping the first occurrence."}]),
  rp([{text:"Pattern registry: ", bold:true},{text:"PATTERN_REGISTRY is a dict mapping human-readable names to regex strings. Patterns are compiled with re.IGNORECASE."}]),
  ...spacer(1),
  makeTable(
    ["Pattern", "Matches"],
    [
      ["Emails",         "RFC-5322-inspired: user@domain.tld"],
      ["Phone Numbers",  "US/Canada: (555) 867-5309, +1-800-555-0100"],
      ["Dates",          "dd/mm/yyyy, mm-dd-yyyy, Month dd, yyyy"],
      ["URLs",           "http:// and https:// with paths and query strings"],
      ["Dollar Amounts", "$1,234.56, $0.99"],
      ["ZIP Codes",      "12345 and 12345-6789 (ZIP+4)"],
      ["IPv4 Addresses", "Four dot-separated octets"],
    ],
    [2800, 6560], CONTENT_W
  ),
  caption("Table 4.2 \u2014 Built-in regex pattern registry"),
  ...spacer(1),
  rp([{text:"Export: ", bold:true},{text:"export_to_json() and export_to_csv() are standalone functions separate from extraction, called from the UI after filtering results without re-running the scan."}]),
  rp([{text:"Library: ", bold:true},{text:"pypdf (text), re, csv, json (stdlib)"}]),

  h(2, "4.13 Metadata Analysis & Cleaning (core/pdf_analyzer.py)"),
  p("Reads PDF metadata and structural properties, and optionally removes sensitive fields."),
  rp([{text:"Analysis: ", bold:true},{text:"pypdf reader.metadata exposes the legacy docinfo dict (/Title, /Author, /Subject, /Keywords, /Creator, /Producer, /CreationDate, /ModDate). reader.pdf_header gives the PDF version string. Text detection samples up to 3 pages for 20+ characters."}]),
  rp([{text:"Cleaning algorithm: ", bold:true},{text:"pikepdf.open_metadata() returns a context manager that handles XMP re-serialisation on exit. Both the XMP stream (dc:title, dc:creator, etc.) and the legacy docinfo dict (/Title, /Author, etc.) are cleaned independently because well-formed PDFs may carry the same field in both locations."}]),
  rp([{text:"PDFMetadata dataclass: ", bold:true},{text:"title, author, subject, keywords, creator, producer, creation_date, mod_date, pdf_version, page_count, file_size, has_text, is_scanned, is_encrypted."}]),
  rp([{text:"Libraries: ", bold:true},{text:"pypdf, pikepdf"}]),

  h(2, "4.14 Batch Processing (core/pdf_batch.py)"),
  p("Processes a queue of file-operation pairs sequentially by dispatching to individual core functions."),
  rp([{text:"Architecture: ", bold:true},{text:"The batch engine is a thin dispatcher. It calls the same core functions used by the individual tool views, so any fix to a single tool is automatically reflected in batch mode."}]),
  rp([{text:"Progress mapping: ", bold:true},{text:"Task i of N occupies global range [i/N*100, (i+1)/N*100]. A sub_progress closure with captured start_pct and end_pct performs linear interpolation: mapped = start + int(pct * (end-start) / 100). This ensures the global bar advances smoothly through the full queue."}]),
  rp([{text:"Error handling: ", bold:true},{text:"stop_on_error=False (default) \u2014 all tasks run; errors collected. stop_on_error=True \u2014 first error aborts remaining tasks."}]),
  rp([{text:"Supported operations: ", bold:true},{text:"compress, watermark (text), page numbers, encrypt, extract text. Constants OP_COMPRESS, OP_WATERMARK, OP_PAGE_NUMBERS, OP_ENCRYPT, OP_EXTRACT_TEXT are plain strings for JSON-serialisable settings."}]),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 5. USER INTERFACE ARCHITECTURE
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "5. User Interface Architecture"),

  h(2, "5.1 MainWindow"),
  p("QMainWindow subclass. Hosts the three-panel layout (NavSidebar | QSplitter[QStackedWidget + SettingsPanel]). Instantiates all 13 views at startup and registers keyboard shortcuts."),
  ...spacer(1),
  makeTable(
    ["Shortcut",   "Action"],
    [
      ["Ctrl+1 \u2013 Ctrl+9", "Switch to the Nth view in VIEW_KEYS order"],
      ["Ctrl+D",               "Toggle dark/light theme"],
      ["Ctrl+,",               "Show/hide the settings panel"],
    ],
    [3000, 6360], CONTENT_W
  ),
  caption("Table 5.1 \u2014 Global keyboard shortcuts"),
  ...spacer(1),
  p("Window geometry (size and position) is saved via QSettings on closeEvent and restored via restoreGeometry() at startup. The VIEW_KEYS list defines both the QStackedWidget index order and the Ctrl+N shortcut numbering."),

  h(2, "5.2 NavSidebar (ui/widgets/sidebar.py)"),
  p("A QScrollArea wrapping a vertical layout with three regions: a \u201CCore Tools\u201D group (7 tools), an \u201CAnalysis & Extraction\u201D group (6 tools), and a Recent Files section at the bottom. Each tool is a NavButton (QPushButton with object name \u201CNavButton\u201D and an active property used in QSS). set_active(key) sets active=\u201Ctrue\u201D on the matching button and \u201Cfalse\u201D on all others, triggering the highlighted style via QSS dynamic property selectors. Signals: view_changed(str) and recent_file_opened(Path)."),

  h(2, "5.3 ProgressOverlay (ui/widgets/progress_overlay.py)"),
  p("A semi-transparent QWidget child of QStackedWidget, raised above all views during operations. Contains a title label (#ProgressTitle), a status label (#ProgressStatus), a QProgressBar, and an optional Cancel button. The overlay is sized to match the stack via MainWindow.resizeEvent. WorkerManager calls show_operation(title, cancellable) to display it and hide_operation() when the worker finishes."),

  h(2, "5.4 FileDropZone (ui/widgets/drop_zone.py)"),
  p("A custom QFrame subclass. Accepts dragEnterEvent and dropEvent. On drag enter, sets the drag_active Qt property to \u201Ctrue\u201D, triggering the QSS highlighted border (#FileDropZone[drag_active=\u201Ctrue\u201D]). On drop, filters URLs to the accepted types (PDF or image) and emits files_dropped(list[Path])."),

  h(2, "5.5 SettingsPanel (ui/widgets/settings_panel.py)"),
  p("A fixed-width (220 px) right panel. Views call update_for_file(path, extra_rows) after a file is dropped to show file metadata (size, page count, PDF version). They call update_with_result(result) after an operation completes to show output size, savings percentage, and the result message. Labels use #InfoKey (muted small caps) and #InfoValue (semibold) object names for consistent QSS styling."),

  h(2, "5.6 DraggableFileList (ui/widgets/file_list.py)"),
  p("A QListWidget subclass that accepts internal drag-and-drop reordering. Used in the Merge view to let users establish the merge order. Emits order_changed(list[Path]) after every reorder operation. Drag-and-drop handling uses Qt\u2019s built-in InternalMove drag mode with a custom dropEvent override to read the new item order."),

  h(2, "5.7 ThumbnailGrid (ui/widgets/page_thumbnail.py)"),
  p("A scrollable grid of page thumbnail widgets for the Edit view. Each thumbnail is a QLabel displaying a downscaled page image (rendered via pdf2image) with a page number overlay. Thumbnails are selectable (click/Ctrl+click/Shift+click). The selected set is used as the target for rotate and delete operations. load_pdf(path) triggers background thumbnail generation."),

  h(2, "5.8 Theme System (utils/theme.py)"),
  p("The theme system uses a single colour dictionary (DARK_COLORS or LIGHT_COLORS, 28 keys each) to parameterise a large QSS template string. build_stylesheet(c) generates the full application QSS by f-string interpolation. Both stylesheets are generated once at module import as constants. apply_theme(app, dark) sets both the QPalette (for native/OS widgets) and setStyleSheet (for custom-styled widgets). Toggling themes is Ctrl+D and takes effect instantly without restarting any views."),
  p("Named object IDs (#AccentButton, #Card, #NavButton[active=\u201Ctrue\u201D], etc.) are used throughout QSS rather than widget-type selectors to prevent style bleed between structurally similar widgets with different roles."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 6. UTILITY INFRASTRUCTURE
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "6. Utility Infrastructure"),

  h(2, "6.1 Exception Hierarchy (utils/exceptions.py)"),
  p("All application-specific exceptions inherit from PDFForgeError (which inherits Exception). PDFWorker.run() catches PDFForgeError to emit user-facing messages and lets all other exceptions reach the global logger as unexpected bugs."),
  ...spacer(1),
  makeTable(
    ["Exception Class", "Parent", "Trigger Condition"],
    [
      ["PDFForgeError",       "Exception",           "Base class for all expected errors."],
      ["FileValidationError", "PDFForgeError",        "File missing, wrong type, empty, too large, bad magic bytes."],
      ["PDFReadError",        "PDFForgeError",        "File unreadable, corrupt, or password-protected."],
      ["PDFWriteError",       "PDFForgeError",        "Output file cannot be created or written."],
      ["PDFProcessingError",  "PDFForgeError",        "Base class for tool-specific failures."],
      ["MergeError",          "PDFProcessingError",   "Merge-specific failures (< 2 files, write error)."],
      ["SplitError",          "PDFProcessingError",   "Invalid range or no pages after split."],
      ["CompressError",       "PDFProcessingError",   "pikepdf compression failure."],
      ["ConvertError",        "PDFProcessingError",   "Rendering or PDF creation failure."],
      ["EditError",           "PDFProcessingError",   "No pages after deletions; write failure."],
      ["WatermarkError",      "PDFProcessingError",   "Missing watermark image; write failure."],
      ["SecurityError",       "PDFProcessingError",   "Wrong password; encryption/decryption error."],
      ["PageNumberError",     "PDFProcessingError",   "Write failure during page numbering."],
      ["TextExtractionError", "PDFProcessingError",   "Output file write failure."],
      ["OCRError",            "PDFProcessingError",   "Rendering or Tesseract failure on any page."],
      ["RegexExtractError",   "PDFProcessingError",   "Pattern extraction failure."],
      ["AnalyzerError",       "PDFProcessingError",   "Metadata read or clean failure."],
      ["BatchError",          "PDFProcessingError",   "Empty task list or unknown operation key."],
      ["DependencyError",     "PDFForgeError",        "Required optional library or binary missing."],
    ],
    [2800, 2400, 4160], CONTENT_W
  ),
  caption("Table 6.1 \u2014 Complete exception hierarchy"),
  ...spacer(1),

  h(2, "6.2 Validation System (utils/validators.py)"),
  p("Five validation functions are called at the entry point of every core function. Failing early with a clear message avoids cryptic internal library errors mid-way through expensive operations."),
  ...spacer(1),
  makeTable(
    ["Function", "Checks Performed"],
    [
      ["validate_pdf_file(path)",      "Exists, .pdf extension, non-empty, \u2264 500 MB, first 4 bytes == %PDF"],
      ["validate_image_file(path)",    "Exists, supported extension (.jpg/.png/.bmp/.tiff/.webp), non-empty"],
      ["validate_page_range(str, n)",  "Non-empty, valid syntax, start \u2264 end, all values in [1, n]"],
      ["validate_output_path(path)",   "Parent directory exists and is writable"],
      ["validate_output_dir(dir)",     "Directory exists and is writable"],
    ],
    [3200, 6160], CONTENT_W
  ),
  caption("Table 6.2 \u2014 Validation functions and checks"),
  ...spacer(1),

  h(2, "6.3 Configuration Management (utils/config.py)"),
  p("AppConfig is a plain Python dataclass with all persisted preferences. ConfigManager wraps QSettings (lazily initialised on first use) with typed load() and save() methods. QSettings uses the platform\u2019s native store (plist on macOS, registry on Windows, INI on Linux) under the application name \u201CPDFForge\u201D."),
  p("Recent files: maintained as an ordered list (most-recent first) capped at 10 entries. add_recent_file(path) atomically loads, updates, and saves in one call. Deduplication: if the path already exists, it is removed from its current position and inserted at index 0."),

  h(2, "6.4 File Handler (utils/file_handler.py)"),
  p("Manages a shared temporary directory created once at first use and registered with atexit for automatic cleanup. make_operation_temp_dir() creates a UUID-named subdirectory for each operation, preventing conflicts in batch mode. Also provides thin QFileDialog wrappers (get_open_pdf_paths, get_save_pdf_path, get_open_image_paths, get_save_directory) that return typed Path objects."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 7. DATA STRUCTURES
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "7. Key Data Structures"),

  h(2, "7.1 Input Dataclasses"),
  p("Every core function receives exactly one typed input dataclass. This approach prevents argument-order bugs, allows default values, and makes call sites self-documenting. All dataclasses are defined in their respective core module."),
  ...spacer(1),
  makeTable(
    ["Dataclass", "Module", "Key Fields"],
    [
      ["MergeInput",           "pdf_merge.py",         "files: list, output: Path"],
      ["SplitInput",           "pdf_split.py",         "file, output_dir, mode, range_str, every_n"],
      ["CompressInput",        "pdf_compress.py",      "file, output, level: int (1\u20135)"],
      ["ConvertInput",         "pdf_convert.py",       "mode, file, files, output_dir, output, format, dpi, page_size"],
      ["EditInput",            "pdf_edit.py",          "file, output, operations: list[ReorderOp|RotateOp|DeleteOp]"],
      ["ReorderOp",            "pdf_edit.py",          "new_order: list[int] (0-based indices)"],
      ["RotateOp",             "pdf_edit.py",          "pages: list[int], angle: int (90|180|270)"],
      ["DeleteOp",             "pdf_edit.py",          "pages: list[int]"],
      ["WatermarkInput",       "pdf_watermark.py",     "file, output, mode, text, font_name, font_size, color_hex, opacity, position, image_path, image_scale, image_opacity"],
      ["SecurityInput",        "pdf_security.py",      "file, output, mode, user_password, owner_password, encryption_level, 6 allow_* booleans"],
      ["PageNumberInput",      "pdf_page_numbers.py",  "file, output, position, fmt, start_number, font_name, font_size, margin, color_hex, skip_first"],
      ["TextExtractionInput",  "pdf_text_extract.py",  "file, output, include_page_headers, page_separator"],
      ["OCRInput",             "pdf_ocr.py",           "file, output, language, dpi, include_page_headers"],
      ["RegexExtractionInput", "pdf_regex_extract.py", "file, patterns: list[str]"],
      ["AnalyzerInput",        "pdf_analyzer.py",      "file: Path"],
      ["CleanMetadataInput",   "pdf_analyzer.py",      "file, output, clear_title/author/subject/keywords/creator/producer/dates: bool"],
      ["BatchInput",           "pdf_batch.py",         "tasks: list[BatchTask], stop_on_error: bool"],
      ["BatchTask",            "pdf_batch.py",         "file, operation, settings: dict, output_dir, status, error_msg"],
    ],
    [2800, 2400, 4160], CONTENT_W
  ),
  caption("Table 7.1 \u2014 All input dataclasses and their key fields"),
  ...spacer(1),

  h(2, "7.2 RegexMatch"),
  p("A lightweight result record produced by extract_patterns():"),
  code("@dataclass"),
  code("class RegexMatch:"),
  code("    pattern_name: str   # e.g. 'Emails'"),
  code("    value: str          # the matched string"),
  code("    page: int           # 1-indexed page number of first occurrence"),
  ...spacer(1),
  p("A list of RegexMatch objects is stored in OperationResult.extra['matches'] and passed directly to export_to_json() or export_to_csv()."),

  h(2, "7.3 PDFMetadata"),
  p("Produced by analyze_pdf() and stored in OperationResult.extra['metadata']:"),
  code("@dataclass"),
  code("class PDFMetadata:"),
  code("    title, author, subject, keywords: str"),
  code("    creator, producer: str"),
  code("    creation_date, mod_date, pdf_version: str"),
  code("    page_count: int"),
  code("    file_size: int      # bytes"),
  code("    has_text: bool      # PDF has a selectable text layer"),
  code("    is_scanned: bool    # likely scanned image, no text layer"),
  code("    is_encrypted: bool"),
  ...spacer(1),

  h(2, "7.4 AppConfig"),
  code("@dataclass"),
  code("class AppConfig:"),
  code("    theme: str = 'dark'"),
  code("    last_input_dir: str = ''"),
  code("    last_output_dir: str = ''"),
  code("    recent_files: list = []        # list[str], most-recent first, max 10"),
  code("    compress_level: int = 3"),
  code("    convert_dpi: int = 150"),
  code("    convert_format: str = 'PNG'"),
  code("    watermark_opacity: float = 0.3"),
  code("    window_geometry: bytes = b''   # serialised QByteArray"),
  code("    window_state: bytes = b''"),
  ...spacer(1),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 8. ALGORITHMS
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "8. Algorithms & Techniques"),

  h(2, "8.1 Page Range Parser"),
  p("validate_page_range(range_str, total) in utils/validators.py parses human-entered strings such as \u201C1-3, 5, 7-9\u201D into a list of inclusive (start, end) tuples."),
  p("Algorithm: split on [,;]; for each segment strip whitespace and apply fullmatch(r\u2019(\\d+)(?:-(\\d+))?\u2019); validate start \u2264 end \u2264 total and both \u2265 1. Raises FileValidationError with a descriptive message on any violation. All values are 1-indexed to match user expectations; the caller converts to 0-indexed slice operations."),

  h(2, "8.2 Batch Progress Slice Mapping"),
  p("The batch engine maps per-task progress [0, 100] into a global slice using a linear interpolation closure. For task i of N tasks:"),
  code("start_pct = int(i / N * 100)"),
  code("end_pct   = int((i + 1) / N * 100)"),
  code(""),
  code("def sub_progress(pct, msg, _s=start_pct, _e=end_pct):"),
  code("    mapped = _s + int(pct * (_e - _s) / 100)"),
  code("    progress_cb(mapped, f'[{i+1}/{N}] {filename}: {msg}')"),
  ...spacer(1),
  p("Default argument capture (_s=start_pct, _e=end_pct) is required because Python closures capture variables by reference, not value. Without the defaults, all closures would reference the same loop-variable values after the loop ends."),

  h(2, "8.3 Image Compression in pikepdf"),
  p("The compression pipeline in _recompress_images() iterates the PDF\u2019s image objects via pikepdf\u2019s page.images property dictionary. For each image object: (1) raw.as_pil_image() decodes the PDF image into a PIL Image; (2) img.convert(\u201CRGB\u201D) strips alpha channels incompatible with JPEG; (3) PIL save to BytesIO with JPEG format and the target quality; (4) raw.write(buf.read(), filter=pikepdf.Name(\u201C/DCTDecode\u201D)) replaces the original PDF image stream. Images where as_pil_image() raises (soft masks, indexed palettes, JBIG2) are silently skipped with a bare except."),

  h(2, "8.4 Aspect-Ratio Letterboxing (Image-to-PDF)"),
  p("For each image placed on a PDF page:"),
  code("img_aspect  = img_w / img_h"),
  code("page_aspect = page_w / page_h"),
  code("if img_aspect > page_aspect:        # image wider than page"),
  code("    draw_w = page_w"),
  code("    draw_h = page_w / img_aspect    # constrain width, compute height"),
  code("    y_offset = (page_h - draw_h) / 2   # centre vertically"),
  code("else:                               # image taller than page"),
  code("    draw_h = page_h"),
  code("    draw_w = page_h * img_aspect    # constrain height, compute width"),
  code("    x_offset = (page_w - draw_w) / 2   # centre horizontally"),
  ...spacer(1),
  p("This produces pixel-perfect letterboxing with equal margins on the constrained dimension. The image never stretches or crops."),

  h(2, "8.5 Watermark Overlay Generation"),
  p("Each watermark overlay is a single-page PDF buffer generated in memory:"),
  numberedItem("Create a BytesIO buffer."),
  numberedItem("Open a reportlab Canvas at the exact page dimensions (read from mediabox)."),
  numberedItem("Set fill colour with alpha via reportlab Color(r, g, b, alpha=opacity)."),
  numberedItem("Look up position as (x_frac, y_frac, angle) from POSITION_MAP."),
  numberedItem("saveState() \u2192 translate(x, y) \u2192 rotate(angle) \u2192 drawCentredString(0, 0, text) \u2192 restoreState()."),
  numberedItem("canvas.save() \u2192 seek(0) returns the buffer."),
  numberedItem("Wrap buffer in PdfReader; call page.merge_page(wm_reader.pages[0])."),
  p("The canvas coordinate origin is bottom-left in reportlab, so position fractions multiply page dimensions directly. rotate() in reportlab rotates counter-clockwise; the diagonal preset uses 45\u00B0 to produce the conventional draft-stamp appearance."),

  h(2, "8.6 Rotation Accumulation in Page Editing"),
  p("Multiple RotateOps on the same page accumulate correctly:"),
  code("rotation_map[idx] = (rotation_map.get(idx, 0) + op.angle) % 360"),
  ...spacer(1),
  p("The modulo-360 ensures the stored value stays in [0, 360). When applied, page.rotate(rot) is called only if rot != 0, avoiding a no-op call. Two 90\u00B0 rotations correctly produce 180\u00B0; four 90\u00B0 rotations return the page to its original orientation."),

  h(2, "8.7 Scanned Document Detection Heuristic"),
  p("After extracting text from all pages, total_chars counts non-whitespace characters across the document. If total_chars < 20, the result sets has_text=False and is_scanned=True. The threshold of 20 was chosen to be above typical page-number-only content (which could add ~5\u201310 characters per page across a few pages) while still triggering correctly for genuinely scanned documents. The heuristic is intentionally permissive \u2014 false positives (claiming a text PDF is scanned) are worse than false negatives because they cause the user to use OCR unnecessarily on a document that already has selectable text."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 9. LIBRARIES & DEPENDENCIES
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "9. Libraries & Dependencies"),

  h(2, "9.1 Full Dependency Table"),
  ...spacer(1),
  makeTable(
    ["Library", "Version", "License", "Role in PDFForge"],
    [
      ["PyQt6",       "\u2265 6.6.0",  "GPL / Commercial",   "GUI framework: widgets, layouts, signals/slots, threading, QSettings, QSS styling."],
      ["pypdf",       "\u2265 4.0.0",  "BSD-3-Clause",       "PDF reading, page-level writing, text extraction, metadata reading."],
      ["pikepdf",     "\u2265 8.0.0",  "MPL-2.0",            "Stream-level compression, AES-256/128 encryption, XMP metadata access via libqpdf."],
      ["reportlab",   "\u2265 4.0.0",  "BSD / Commercial",   "PDF canvas for watermark and page number overlay generation; images-to-PDF."],
      ["Pillow",      "\u2265 10.0.0", "HPND",               "Image decoding, JPEG re-encoding for compression, alpha channel manipulation for watermarks."],
      ["pdf2image",   "\u2265 1.17.0", "MIT",                "Wraps poppler to rasterise PDF pages to PIL Images (thumbnails, OCR input, convert)."],
      ["pytesseract", "\u2265 0.3.10", "Apache-2.0",         "Python subprocess wrapper for the Tesseract OCR binary."],
      ["Tesseract",   "system",        "Apache-2.0",         "C++ OCR engine. Installed separately (brew / apt). Processes PIL Images to text."],
      ["poppler",     "system",        "GPL-2.0",            "PDF rendering backend used by pdf2image. Installed via brew/apt alongside pdf2image."],
    ],
    [1800, 1400, 1900, 4260], CONTENT_W
  ),
  caption("Table 9.1 \u2014 Full dependency stack with versions and licenses"),
  ...spacer(1),

  h(2, "9.2 Standard Library Modules"),
  ...spacer(1),
  makeTable(
    ["Module", "Used For"],
    [
      ["dataclasses",  "Input dataclasses, OperationResult, AppConfig, PDFMetadata, RegexMatch."],
      ["pathlib",      "All file path handling throughout the codebase."],
      ["typing",       "Type annotations (Callable, Optional, Literal, Union)."],
      ["re",           "Pattern compilation and matching in regex extraction."],
      ["csv",          "CSV export in pdf_regex_extract.py."],
      ["json",         "JSON export in pdf_regex_extract.py."],
      ["io",           "BytesIO buffers for in-memory PDF and image generation."],
      ["logging",      "Application-level logging (WARNING level by default)."],
      ["traceback",    "Traceback formatting in the global exception hook."],
      ["tempfile",     "Temporary directory creation (get_app_temp_dir)."],
      ["shutil",       "Recursive temp directory deletion on exit."],
      ["atexit",       "Cleanup registration for the temp directory."],
      ["uuid",         "UUID generation for unique operation temp subdirectory names."],
      ["os",           "os.access() for writable directory checks."],
      ["sys",          "sys.excepthook, sys.path modification, sys.exit."],
    ],
    [2200, 7160], CONTENT_W
  ),
  caption("Table 9.2 \u2014 Python standard library modules and their roles"),
  ...spacer(1),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 10. DESIGN CONSTRAINTS
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "10. Design Constraints"),

  h(2, "10.1 Hard Constraints"),
  ...spacer(1),
  makeTable(
    ["Constraint", "Value", "Rationale"],
    [
      ["Maximum input file size",     "500 MB",          "Above this limit, pypdf and pikepdf may exhaust available memory on typical consumer hardware."],
      ["Maximum recent files",        "10 entries",      "Sidebar space constraint; conventional limit seen in most desktop applications."],
      ["Minimum input files (merge)", "2",               "Merging a single file is a no-op; enforced up front to avoid confusing outputs."],
      ["PDF magic byte check",        "First 4 bytes",   "Guards against non-PDF files with a .pdf extension; reads only 4 bytes so it is fast even on large files."],
      ["Rotation angles",             "90 / 180 / 270\u00B0", "These are the only angles defined by the PDF specification\u2019s page rotation field."],
      ["Encryption levels",           "128-bit or 256-bit", "Corresponds to PDF revision 4 (AES-128) and revision 6 (AES-256) as defined in the PDF specification."],
      ["OCR DPI default",             "300 DPI",         "Minimum recommended by Tesseract documentation for reliable text recognition on body-text documents."],
      ["Background thread count",     "1 per WorkerManager", "WorkerManager\u2019s is_running() guard prevents concurrent operations from the same view."],
      ["Minimum window size",         "980 \u00D7 660 px",    "Below this the three-panel layout clips content. Enforced via QMainWindow.setMinimumSize()."],
    ],
    [2600, 2000, 4760], CONTENT_W
  ),
  caption("Table 10.1 \u2014 Hard system constraints"),
  ...spacer(1),

  h(2, "10.2 Architectural Constraints"),
  bullet("Core modules must have zero PyQt6 imports. Verified by the absence of any Qt symbol in core/ files."),
  bullet("All core functions must accept exactly (inputs: SomeInput, progress_cb: Callable) and return OperationResult. This contract enables WorkerManager to call any core function without knowing its specifics."),
  bullet("Every view\u2019s _on_file_dropped handler must call ConfigManager.add_recent_file(). Enforced by code review convention."),
  bullet("ProgressOverlay must not be shown inside the sidebar or settings panel \u2014 its parent is the QStackedWidget."),
  bullet("QSS must use named object IDs, not widget-type selectors, to avoid style bleed between structurally similar widgets with different roles."),
  bullet("No external network calls anywhere in the codebase. Verified by the absence of urllib, requests, http.client, or similar in all modules."),

  h(2, "10.3 Compatibility Constraints"),
  bullet("Python 3.11+ required for match/case syntax (not yet used but planned) and improved typing.Literal support."),
  bullet("PyQt6 6.6.0+ required. QShortcut was moved from QtWidgets to QtGui in PyQt6; the import must reflect this."),
  bullet("AA_UseHighDpiPixmaps removed: this attribute was deprecated and removed in Qt6 where high-DPI support is automatic."),
  bullet("System font selection: Inter if available, SF Pro Display if on macOS, Helvetica Neue as universal fallback. Avoids QSS font-family warnings for fonts not installed on the system."),
  bullet("Tesseract binary must be on system PATH. pytesseract does not bundle it. Installation is platform-specific (brew, apt, Windows installer)."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 11. IMPLEMENTATION CHALLENGES & SOLUTIONS
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "11. Implementation Challenges & Solutions"),

  h(2, "11.1 Thread Safety Without Mutexes"),
  p("Challenge: Core functions run on background threads and need to report progress to UI widgets on the main thread. Directly calling Qt widget methods from a background thread causes undefined behaviour."),
  p("Solution: QObject.moveToThread() ensures all signals emitted by the worker are automatically QueuedConnections to any slot connected on a different thread. Qt enqueues the signal delivery as an event to the target thread\u2019s event loop. No mutexes, no explicit cross-thread marshalling \u2014 correctness is guaranteed by the signal mechanism."),

  h(2, "11.2 Cancellation Without Polling"),
  p("Challenge: Cancelling a running operation requires cooperating with code running on a different thread. Shared mutable state would require a lock. Killing the thread directly would leave file handles and PDF objects unclosed."),
  p("Solution: QThread.requestInterruption() sets a thread-local flag. PDFWorker._emit_progress() calls QThread.currentThread().isInterruptionRequested() before each emission. If true, it raises PDFForgeError(\u201COperation cancelled\u201D). The worker\u2019s run() method catches PDFForgeError and emits error(). Python\u2019s exception propagation unwinds the call stack cleanly, closing any context managers (pikepdf PDF contexts, open file handles) on the way out."),

  h(2, "11.3 Mixed-Size PDF Watermarking"),
  p("Challenge: PDFs often contain pages of different sizes (e.g. portrait body pages and landscape appendices). A watermark overlay sized for one page would be misaligned on another."),
  p("Solution: A fresh overlay buffer is generated per page inside the loop, sized to each page\u2019s individual mediabox dimensions. The POSITION_MAP fractions are then multiplied by the per-page width and height, so the watermark lands at the correct position on every page."),

  h(2, "11.4 PDF Security Handler Permissions"),
  p("Challenge: The PDF specification\u2019s permission bit names (print_lowres, modify_assembly, extract) do not match user-facing concepts (allow_print, allow_reorder, allow_copy). Mapping them incorrectly silently produces wrong behaviour."),
  p("Solution: SecurityInput uses user-facing field names (allow_print, allow_copy, allow_modify, allow_annotations, allow_forms, allow_print_highres). The _encrypt() function explicitly maps each to the pikepdf.Permissions argument it controls, with the mapping documented in the code."),

  h(2, "11.5 Batch Progress Closure Capture Bug"),
  p("Challenge: The batch progress closure captures loop variables by reference in Python. Without care, all N closures would reference the same i, start_pct, and end_pct values after the loop ends."),
  p("Solution: Default argument capture in the closure definition: def sub_progress(pct, msg, _s=start_pct, _e=end_pct). Default arguments are evaluated at function definition time, so each closure captures its own copy of start_pct and end_pct."),

  h(2, "11.6 QGroupBox Title Clipping"),
  p("Challenge: QGroupBox titles were clipping into the box border on macOS with PyQt6, making some permission labels in the Security view invisible."),
  p("Solution: Replaced QGroupBox entirely with a plain QFrame(objectName=\u201CCard\u201D) containing a QLabel(objectName=\u201CSectionHeader\u201D) as the section title and a QGridLayout for the checkboxes. This avoids the platform-dependent QGroupBox title positioning entirely."),

  h(2, "11.7 Tall-View Layout Overflow"),
  p("Challenge: The Watermark and Security views contain many controls. On screens smaller than 1200px height, bottom controls (including the action button) were hidden below the visible area with no scroll."),
  p("Solution: Every view with many controls uses a QScrollArea (no frame, widgetResizable=True, vertical scroll only) for the content region. The action button is placed in a fixed-height (64 px) bottom bar outside the scroll area, ensuring it is always visible regardless of window height."),

  h(2, "11.8 OCR Dependency Graceful Degradation"),
  p("Challenge: pytesseract and pdf2image are optional. If the user has not installed Tesseract, importing these modules raises ImportError. Raising at import time would crash startup."),
  p("Solution: check_ocr_available() wraps both imports in try/except and returns a (bool, hint_str) tuple. Imports are only attempted inside run_ocr(), not at module load time. The OCRView calls check_ocr_available() at __init__ time (safe because the modules exist even if Tesseract is absent). If unavailable, an amber QFrame banner explains what to install and the AccentButton is disabled."),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 12. CLASS & MODULE SUMMARY
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "12. Complete Class & Module Reference"),

  h(2, "12.1 Core Module Classes"),
  ...spacer(1),
  makeTable(
    ["Module", "Classes / Functions", "Description"],
    [
      ["core/__init__.py",         "OperationResult",                         "Universal return type for all core functions."],
      ["core/pdf_merge.py",        "MergeInput, merge_pdfs()",                "Sequential PDF page concatenation."],
      ["core/pdf_split.py",        "SplitInput, split_pdf(), _split_by_ranges(), _split_every_n()", "Range and chunk splitting."],
      ["core/pdf_compress.py",     "CompressInput, compress_pdf(), _recompress_images(), _fmt()", "Stream + image compression."],
      ["core/pdf_convert.py",      "ConvertInput, convert_pdf(), _pdf_to_images(), _images_to_pdf()", "Bidirectional PDF\u21C4image."],
      ["core/pdf_edit.py",         "ReorderOp, RotateOp, DeleteOp, EditInput, apply_edits()", "Single-pass page operations."],
      ["core/pdf_watermark.py",    "WatermarkInput, add_watermark(), _create_text_watermark(), _create_image_watermark(), _hex_to_rgb()", "Text/image overlays."],
      ["core/pdf_security.py",     "SecurityInput, process_security(), _encrypt(), _decrypt()", "AES-256/128 encrypt/decrypt."],
      ["core/pdf_page_numbers.py", "PageNumberInput, add_page_numbers(), _format_label(), _make_overlay()", "Page number stamping."],
      ["core/pdf_text_extract.py", "TextExtractionInput, extract_text(), extract_text_preview()", "Text layer extraction."],
      ["core/pdf_ocr.py",          "OCRInput, run_ocr(), check_ocr_available(), LANGUAGES", "Tesseract OCR pipeline."],
      ["core/pdf_regex_extract.py","RegexMatch, RegexExtractionInput, extract_patterns(), export_to_json(), export_to_csv(), PATTERN_REGISTRY", "Pattern scanning."],
      ["core/pdf_analyzer.py",     "PDFMetadata, AnalyzerInput, CleanMetadataInput, analyze_pdf(), clean_metadata(), _safe(), _clean_field(), _remove_key()", "Metadata."],
      ["core/pdf_batch.py",        "BatchTask, BatchInput, run_batch(), _dispatch(), OP_* constants", "Queue dispatcher."],
    ],
    [2800, 3400, 3160], CONTENT_W
  ),
  caption("Table 12.1 \u2014 Core module classes and functions"),
  ...spacer(1),

  h(2, "12.2 UI Module Classes"),
  ...spacer(1),
  makeTable(
    ["Module", "Class", "Description"],
    [
      ["ui/main_window.py",          "MainWindow",         "Top-level QMainWindow; layout, view stack, shortcuts, geometry."],
      ["ui/merge_view.py",           "MergeView",          "Drag-to-reorder file list; merge operation."],
      ["ui/split_view.py",           "SplitView",          "Range and every-N split modes."],
      ["ui/compress_view.py",        "CompressView",       "Compression level selector."],
      ["ui/convert_view.py",         "ConvertView",        "Tabbed PDF\u2194image conversion."],
      ["ui/edit_view.py",            "EditView",           "Thumbnail grid with rotate/delete/reorder toolbar."],
      ["ui/watermark_view.py",       "WatermarkView",      "Tabbed text/image watermark with 9-position picker."],
      ["ui/security_view.py",        "SecurityView",       "Tabbed encrypt (AES-256/128 + permissions) / decrypt."],
      ["ui/page_numbers_view.py",    "PageNumbersView",    "Position, format, font, color, skip-first controls."],
      ["ui/text_extract_view.py",    "TextExtractView",    "Extraction options + scanned-page warning."],
      ["ui/ocr_view.py",             "OCRView",            "Dependency banner, language/DPI selector."],
      ["ui/regex_extract_view.py",   "RegexExtractView",   "Pattern checkboxes, results table, CSV/JSON export."],
      ["ui/analyzer_view.py",        "AnalyzerView",       "Metadata display table + clean metadata tab."],
      ["ui/batch_view.py",           "BatchView",          "File queue + operation selector + task status list."],
      ["ui/widgets/sidebar.py",      "NavSidebar, NavButton, RecentFilesSection", "Scrollable tool navigation."],
      ["ui/widgets/progress_overlay.py", "ProgressOverlay", "Semi-transparent blocking overlay during operations."],
      ["ui/widgets/drop_zone.py",    "FileDropZone",       "Drag-and-drop file input widget."],
      ["ui/widgets/file_list.py",    "DraggableFileList",  "Reorderable file list for merge view."],
      ["ui/widgets/page_thumbnail.py","ThumbnailGrid",     "PDF page thumbnail grid for edit view."],
      ["ui/widgets/settings_panel.py","SettingsPanel",     "File metadata and result display panel."],
      ["ui/widgets/styled_button.py","AccentButton, GhostButton, DangerButton, IconButton", "Typed button variants."],
    ],
    [3200, 2600, 3560], CONTENT_W
  ),
  caption("Table 12.2 \u2014 UI module classes"),
  ...spacer(1),

  h(2, "12.3 Utility Module Classes"),
  ...spacer(1),
  makeTable(
    ["Module", "Classes / Functions", "Description"],
    [
      ["utils/worker.py",      "PDFWorker, WorkerManager",                                  "Threading infrastructure."],
      ["utils/config.py",      "AppConfig, ConfigManager",                                  "Settings persistence via QSettings."],
      ["utils/exceptions.py",  "PDFForgeError + 18 subclasses",                            "Exception hierarchy."],
      ["utils/validators.py",  "validate_pdf_file(), validate_image_file(), validate_page_range(), validate_output_path(), validate_output_dir()", "Pre-flight checks."],
      ["utils/file_handler.py","get_app_temp_dir(), make_operation_temp_dir(), cleanup_on_exit(), get_file_size_str(), auto_name_output(), get_open_pdf_paths(), get_save_pdf_path(), get_open_image_paths(), get_save_directory()", "I/O helpers."],
      ["utils/theme.py",       "DARK_COLORS, LIGHT_COLORS, build_stylesheet(), apply_theme(), is_dark(), get_colors()", "Dark/light theme."],
    ],
    [2800, 3400, 3160], CONTENT_W
  ),
  caption("Table 12.3 \u2014 Utility module classes and functions"),
  ...spacer(1),

  new Paragraph({ children: [new PageBreak()] }),

  // ═══════════════════════════════════════════════════════════════════════════
  // 13. CONCLUSION
  // ═══════════════════════════════════════════════════════════════════════════
  h(1, "13. Conclusion"),

  p("PDFForge demonstrates that a fully offline, feature-complete desktop PDF toolkit can be built with the Python ecosystem alone, without resorting to native C++ extensions or cloud backends. The application covers 13 PDF operations across six functional categories, all accessible through a single coherent dark-mode interface."),
  p("Three architectural decisions proved particularly valuable in practice. First, the strict core/UI separation meant that the processing logic could be developed and debugged independently of the interface, and the batch processing engine could reuse all existing tool implementations without any modification. Second, the QObject.moveToThread worker pattern provided thread-safe progress reporting and cancellation without any explicit synchronisation primitives, significantly reducing the risk of deadlocks or race conditions. Third, the universal OperationResult return type gave the UI a single code path for displaying success and failure feedback regardless of which tool produced the result."),
  p("The system\u2019s graceful degradation approach \u2014 checking for optional dependencies at view construction time and disabling specific tools rather than failing at startup \u2014 ensures that users without Tesseract installed can still use all 12 other tools without any error dialogs."),
  p("Areas identified for future extension include: adding a PDF annotation tool (highlights, sticky notes), supporting PDF/A compliance validation, implementing a workflow builder that chains multiple operations, and adding a preview pane that renders pages live using pdf2image as the user adjusts watermark and page number settings."),

  divider(),
  ...spacer(1),

  // REFERENCES
  h(1, "References"),
  p("pypdf Documentation. (2024). pypdf \u2014 A pure-python PDF library. https://pypdf.readthedocs.io"),
  p("pikepdf Documentation. (2024). pikepdf \u2014 A Python library for PDF manipulation. https://pikepdf.readthedocs.io"),
  p("ReportLab Documentation. (2024). ReportLab PDF Library User Guide. https://docs.reportlab.com"),
  p("Qt Documentation. (2024). Qt for Python (PyQt6) \u2014 Signals and Slots. https://doc.qt.io/qt-6/signalsandslots.html"),
  p("Qt Documentation. (2024). QThread \u2014 Detailed Description. https://doc.qt.io/qt-6/qthread.html"),
  p("Tesseract OCR. (2024). Tesseract documentation. https://tesseract-ocr.github.io"),
  p("PDF Association. (2008). PDF 32000-1:2008 \u2014 Document management \u2014 Portable Document Format. ISO Standard."),
  p("pdf2image Documentation. (2024). pdf2image \u2014 A python module that wraps pdftoppm. https://github.com/Belval/pdf2image"),
  p("Pillow Documentation. (2024). Pillow \u2014 The Python Imaging Library Fork. https://pillow.readthedocs.io"),
  p("Python Software Foundation. (2024). Python 3.11 dataclasses module. https://docs.python.org/3/library/dataclasses.html"),
  p("Python Software Foundation. (2024). Python 3.11 re module \u2014 Regular expression operations. https://docs.python.org/3/library/re.html"),

];

// ── Build document ──────────────────────────────────────────────────────────
const doc = new Document({
  numbering: {
    config: [
      {
        reference: "bullets",
        levels: [{
          level: 0, format: LevelFormat.BULLET, text: "\u2022",
          alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 540, hanging: 360 } } }
        }]
      },
      {
        reference: "numbers",
        levels: [{
          level: 0, format: LevelFormat.DECIMAL, text: "%1.",
          alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 540, hanging: 360 } } }
        }]
      },
    ]
  },
  styles: {
    default: {
      document: { run: { font: "Arial", size: 24, color: SLATE } }
    },
    paragraphStyles: [
      {
        id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 40, bold: true, color: ACCENT, font: "Arial" },
        paragraph: { spacing: { before: 360, after: 120 }, outlineLevel: 0 }
      },
      {
        id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 32, bold: true, color: ACCENT, font: "Arial" },
        paragraph: { spacing: { before: 300, after: 120 }, outlineLevel: 1 }
      },
      {
        id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, color: ACCENT2, font: "Arial" },
        paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 2 }
      },
      {
        id: "Heading4", name: "Heading 4", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 24, bold: true, color: SLATE, font: "Arial" },
        paragraph: { spacing: { before: 180, after: 80 }, outlineLevel: 3 }
      },
    ]
  },
  sections: [{
    properties: {
      page: {
        size: { width: 12240, height: 15840 },
        margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 }
      }
    },
    headers: {
      default: new Header({
        children: [new Paragraph({
          border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: MID_BG } },
          children: [
            new TextRun({ text: "PDFForge \u2014 Technical Research Report", font: "Arial", size: 20, color: MUTED }),
            new TextRun({ text: "\t", font: "Arial" }),
            new TextRun({ text: "Confidential \u00B7 April 2026", font: "Arial", size: 20, color: MUTED }),
          ],
          tabStops: [{ type: "right", position: 8640 }],
        })]
      })
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          border: { top: { style: BorderStyle.SINGLE, size: 4, color: MID_BG } },
          children: [
            new TextRun({ text: "Page ", font: "Arial", size: 20, color: MUTED }),
            new TextRun({ children: [PageNumber.CURRENT], font: "Arial", size: 20, color: MUTED }),
            new TextRun({ text: " of ", font: "Arial", size: 20, color: MUTED }),
            new TextRun({ children: [PageNumber.TOTAL_PAGES], font: "Arial", size: 20, color: MUTED }),
          ]
        })]
      })
    },
    children,
  }]
});

Packer.toBuffer(doc).then(buffer => {
  fs.writeFileSync('/Users/ani/SFU/PDFForge/PDFForge_Technical_Report.docx', buffer);
  console.log('Report written: PDFForge_Technical_Report.docx');
}).catch(err => {
  console.error('Error:', err);
  process.exit(1);
});
