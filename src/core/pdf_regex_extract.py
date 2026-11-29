"""
Regex-based pattern extraction from PDF text.

Extracts structured data — emails, phone numbers, URLs, dates, and more — by
running compiled regular expressions against the text layer of each PDF page.
This is much faster than OCR for digitally created PDFs because it works
directly on the embedded text without any image processing.

PATTERN_REGISTRY is the authoritative list of built-in patterns. Keys are
human-readable names shown in the UI; values are raw regex strings. Patterns
are compiled once (with IGNORECASE) and reused across all pages.

Deduplication keeps only the first occurrence of each (pattern, value) pair
across the document, which avoids flooding the results list when the same
email address appears on every page of a corporate report.

Results can be exported to JSON or CSV through the standalone helper functions,
which are separate from the main extraction function so they can be called from
the UI at any time without re-running the extraction.
"""

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pypdf import PdfReader

from . import OperationResult
from utils.exceptions import RegexExtractError, PDFReadError
from utils.validators import validate_pdf_file

# Each key is shown as-is in the UI checkbox list.
# Patterns are written to match the most common formatting conventions for
# each data type without being so strict that valid variants are missed.
PATTERN_REGISTRY: dict[str, str] = {
    "Emails":         r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    "Phone Numbers":  r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}",
    # Numeric dates (5/12/2024, 2024-05-12) or month-name dates (May 12, 2024 /
    # 12 May 2024). Month names are spelled out so "Total 5, 2024" is not a date.
    "Dates":          r"\b(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}"
                      r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
                      r"|\d{1,2}(?:st|nd|rd|th)?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?,?\s+\d{4})\b",
    "URLs":           r"https?://[^\s<>\"'{}|\\^`\[\]]+",
    "Dollar Amounts": r"\$\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?",
    "ZIP Codes":      r"\b\d{5}(?:-\d{4})?\b",
    "IPv4 Addresses": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
}


@dataclass
class RegexMatch:
    """A single pattern match found in the document."""
    pattern_name: str
    value: str
    page: int          # 1-indexed page number where the match was found


@dataclass
class RegexExtractionInput:
    """Which patterns to run and against which file."""
    file: Path
    patterns: list = field(default_factory=lambda: list(PATTERN_REGISTRY.keys()))


def extract_patterns(inputs: RegexExtractionInput, progress_cb: Callable) -> OperationResult:
    """Scan every page of a PDF for all selected patterns.

    Compiles each selected pattern once before the page loop to avoid
    recompiling on every page. Deduplication uses a (pattern_name, lowercase_value)
    key so the same address written in different cases is treated as one match.

    The result's `extra["matches"]` is a list of RegexMatch dataclasses. Views
    can iterate it directly or pass it to export_to_json / export_to_csv.

    Raises:
        PDFReadError: if the file cannot be opened or is encrypted.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)

    progress_cb(5, "Opening PDF…")
    try:
        reader = PdfReader(str(inputs.file))
    except Exception as e:
        raise PDFReadError(f"Cannot read '{inputs.file.name}': {e}")

    if reader.is_encrypted:
        raise PDFReadError("PDF is password-protected. Decrypt it first.")

    total = len(reader.pages)
    matches: list[RegexMatch] = []

    # Compile only the patterns the user selected
    selected_patterns = {
        name: re.compile(PATTERN_REGISTRY[name], re.IGNORECASE)
        for name in inputs.patterns
        if name in PATTERN_REGISTRY
    }

    for i, page in enumerate(reader.pages):
        progress_cb(int(5 + (i / total) * 90), f"Scanning page {i + 1}/{total}…")
        text = page.extract_text() or ""
        for name, pattern in selected_patterns.items():
            for hit in pattern.findall(text):
                # findall returns strings for simple patterns and tuples for
                # patterns with groups — normalise to a plain string in both cases.
                value = hit.strip() if isinstance(hit, str) else hit[0].strip()
                if value:
                    matches.append(RegexMatch(
                        pattern_name=name,
                        value=value,
                        page=i + 1,
                    ))

    # Keep only the first occurrence of each (pattern, value) pair
    seen: set[tuple] = set()
    unique: list[RegexMatch] = []
    for m in matches:
        key = (m.pattern_name, m.value.lower())
        if key not in seen:
            seen.add(key)
            unique.append(m)

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        pages_count=total,
        message=f"Found {len(unique)} unique matches across {len(selected_patterns)} pattern(s).",
        extra={"matches": unique},
    )


def export_to_json(matches: list[RegexMatch], output: Path) -> None:
    """Serialize a list of matches to a pretty-printed JSON file.

    Each entry contains pattern, value, and page number. The file is written
    in UTF-8 with ensure_ascii=False so international characters are preserved.
    """
    data = [{"pattern": m.pattern_name, "value": m.value, "page": m.page} for m in matches]
    output.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def export_to_csv(matches: list[RegexMatch], output: Path) -> None:
    """Serialize a list of matches to a CSV file with a header row.

    Columns: pattern, value, page. Uses newline="" on open() to let the csv
    module control line endings correctly on all platforms.
    """
    with open(output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["pattern", "value", "page"])
        writer.writeheader()
        for m in matches:
            writer.writerow({"pattern": m.pattern_name, "value": m.value, "page": m.page})
