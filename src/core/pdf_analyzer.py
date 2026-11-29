"""
PDF metadata analysis and cleaning.

The analyzer reads both the XMP metadata stream and the legacy docinfo
dictionary from the PDF, combining them into a single PDFMetadata dataclass
that views can display directly. It also runs a quick text-detection heuristic
on the first few pages to determine whether the PDF has a text layer.

The metadata cleaner uses pikepdf's context-manager API for the XMP stream
(`open_metadata()`), which ensures the XMP document is re-serialised correctly
when the context exits. The legacy docinfo dict is cleaned separately because
it is a distinct data structure and some fields don't have direct XMP counterparts.

Cleaning operates on a copy of the file (written to `output`) rather than
modifying the original in place, which is the safer default for any destructive
operation.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import pikepdf
from pypdf import PdfReader

from . import OperationResult
from utils.exceptions import AnalyzerError, PDFReadError, PDFForgeError
from utils.validators import validate_pdf_file, validate_output_path


@dataclass
class PDFMetadata:
    """All the metadata fields we expose in the UI.

    Fields come from two sources: the XMP metadata stream (authoritative in
    modern PDFs) and the legacy docinfo dictionary (/Author, /Title, etc.).
    pypdf reads docinfo automatically; pikepdf is used for XMP access.
    """
    title: str = ""
    author: str = ""
    subject: str = ""
    keywords: str = ""
    creator: str = ""        # application that created the document
    producer: str = ""       # library that wrote the PDF (e.g. "Adobe PDF Library")
    creation_date: str = ""
    mod_date: str = ""
    pdf_version: str = ""    # e.g. "1.7", "2.0"
    page_count: int = 0
    file_size: int = 0       # bytes
    has_text: bool = False
    is_scanned: bool = False
    is_encrypted: bool = False


@dataclass
class AnalyzerInput:
    """Input for an analysis-only run (no output file needed)."""
    file: Path


@dataclass
class CleanMetadataInput:
    """Input for a metadata cleaning run.

    Each `clear_*` flag controls whether that field is removed from both the
    XMP stream and the legacy docinfo dictionary. Dates and producer are opt-in
    to clear (default False) since they are less sensitive but more disruptive
    to remove.
    """
    file: Path
    output: Path
    clear_title: bool = True
    clear_author: bool = True
    clear_subject: bool = True
    clear_keywords: bool = True
    clear_creator: bool = False
    clear_producer: bool = False
    clear_dates: bool = False


def analyze_pdf(inputs: AnalyzerInput, progress_cb: Callable) -> OperationResult:
    """Read all metadata and structural information from a PDF.

    Progress is distributed across three phases:
      10%  file open
      30%  metadata parsing
      55%  text detection (samples up to 3 pages)
      100% done

    The result's `extra["metadata"]` is a PDFMetadata instance. Views can
    inspect individual fields rather than parsing raw strings.

    Raises:
        PDFReadError: if the file cannot be opened.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)

    progress_cb(10, "Reading PDF…")
    try:
        reader = PdfReader(str(inputs.file))
    except Exception as e:
        raise PDFReadError(f"Cannot read '{inputs.file.name}': {e}")

    meta = PDFMetadata()
    meta.file_size = inputs.file.stat().st_size
    meta.is_encrypted = reader.is_encrypted

    if reader.is_encrypted:
        # Many "encrypted" PDFs only carry an owner password and open with an
        # empty user password. Try that before giving up; without a password
        # pypdf refuses to read pages or metadata at all.
        try:
            unlocked = bool(reader.decrypt(""))
        except Exception:
            unlocked = False
        if not unlocked:
            progress_cb(100, "Done")
            return OperationResult(
                success=True,
                file_size_before=meta.file_size,
                message=f"'{inputs.file.name}' is password-protected — decrypt it to see details.",
                extra={"metadata": meta, "locked": True},
            )

    meta.page_count = len(reader.pages)

    # Strip the leading "%PDF-" prefix from the version header
    try:
        meta.pdf_version = reader.pdf_header
        if meta.pdf_version.startswith("%PDF-"):
            meta.pdf_version = meta.pdf_version[5:]
    except Exception:
        pass

    progress_cb(30, "Reading metadata…")
    if reader.metadata:
        m = reader.metadata
        meta.title         = _safe(m.get("/Title"))
        meta.author        = _safe(m.get("/Author"))
        meta.subject       = _safe(m.get("/Subject"))
        meta.keywords      = _safe(m.get("/Keywords"))
        meta.creator       = _safe(m.get("/Creator"))
        meta.producer      = _safe(m.get("/Producer"))
        meta.creation_date = _safe(m.get("/CreationDate"))
        meta.mod_date      = _safe(m.get("/ModDate"))

    progress_cb(55, "Detecting text content…")
    # Sample the first three pages rather than the whole document to keep
    # analysis fast for large files. 20 characters is an intentionally low
    # threshold — even a single sentence confirms the PDF has a text layer.
    total_chars = 0
    sample = reader.pages[:min(3, meta.page_count)]
    for page in sample:
        text = page.extract_text() or ""
        total_chars += len(text.strip())
    meta.has_text = total_chars > 20
    meta.is_scanned = not meta.has_text and meta.page_count > 0

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        pages_count=meta.page_count,
        file_size_before=meta.file_size,
        message=f"Analyzed '{inputs.file.name}' — {meta.page_count} pages.",
        extra={"metadata": meta},
    )


def clean_metadata(inputs: CleanMetadataInput, progress_cb: Callable) -> OperationResult:
    """Remove selected metadata fields from a PDF and write a cleaned copy.

    Both the XMP metadata stream and the legacy docinfo dictionary are cleaned
    because well-formed PDFs may carry the same information in both locations,
    and only cleaning one would leave residual data.

    Raises:
        AnalyzerError: if the file is encrypted or if any pikepdf call fails.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    progress_cb(10, "Opening PDF…")
    try:
        with pikepdf.open(str(inputs.file)) as pdf:
            progress_cb(40, "Cleaning metadata…")

            # The open_metadata() context manager handles XMP re-serialisation
            # automatically when the 'with' block exits.
            # XMP keys are qualified names without a leading slash. pikepdf
            # would otherwise stamp itself as Producer and add a MetadataDate,
            # undoing the clean — so both behaviours are disabled.
            di = pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False)
            with di:
                _clean_field(di, inputs.clear_title,    "dc:title",       "Title")
                _clean_field(di, inputs.clear_author,   "dc:creator",     "Author")
                _clean_field(di, inputs.clear_subject,  "dc:description", "Subject")
                _clean_field(di, inputs.clear_keywords, "pdf:Keywords",   "Keywords")
                if inputs.clear_keywords:
                    _remove_key(di, "dc:subject")  # XMP keyword bag
                if inputs.clear_creator:
                    _remove_key(di, "xmp:CreatorTool")
                if inputs.clear_producer:
                    _remove_key(di, "pdf:Producer")
                if inputs.clear_dates:
                    _remove_key(di, "xmp:CreateDate")
                    _remove_key(di, "xmp:ModifyDate")
                    _remove_key(di, "xmp:MetadataDate")

            # Also clean the legacy docinfo dict — XMP and docinfo are separate
            # and both may contain the same field.
            if "/Title"    in pdf.docinfo and inputs.clear_title:    del pdf.docinfo["/Title"]
            if "/Author"   in pdf.docinfo and inputs.clear_author:   del pdf.docinfo["/Author"]
            if "/Subject"  in pdf.docinfo and inputs.clear_subject:  del pdf.docinfo["/Subject"]
            if "/Keywords" in pdf.docinfo and inputs.clear_keywords: del pdf.docinfo["/Keywords"]
            if "/Creator"  in pdf.docinfo and inputs.clear_creator:  del pdf.docinfo["/Creator"]
            if "/Producer" in pdf.docinfo and inputs.clear_producer: del pdf.docinfo["/Producer"]
            if inputs.clear_dates:
                for k in ("/CreationDate", "/ModDate"):
                    if k in pdf.docinfo:
                        del pdf.docinfo[k]

            progress_cb(80, "Saving…")
            pdf.save(str(inputs.output))
    except pikepdf.PasswordError:
        raise AnalyzerError("PDF is password-protected.")
    except PDFForgeError:
        raise
    except Exception as e:
        raise AnalyzerError(f"Failed to clean metadata: {e}")

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        file_size_after=inputs.output.stat().st_size,
        message="Metadata cleaned successfully.",
    )


def _safe(val) -> str:
    """Convert a pypdf metadata value to a plain string, returning "" on failure."""
    if val is None:
        return ""
    try:
        return str(val)
    except Exception:
        return ""


def _clean_field(di, should_clean: bool, key: str, label: str):
    """Remove a single key from the XMP metadata object if the flag is set."""
    if not should_clean:
        return
    try:
        if key in di:
            del di[key]
    except Exception:
        pass  # Some keys may be read-only in certain PDF revisions


def _remove_key(di, key: str):
    """Remove a key from the XMP metadata object unconditionally."""
    try:
        if key in di:
            del di[key]
    except Exception:
        pass
