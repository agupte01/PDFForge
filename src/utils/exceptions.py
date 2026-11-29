"""
Exception hierarchy for PDFForge.

All application-specific exceptions inherit from PDFForgeError, which itself
inherits from the built-in Exception. This makes it trivial to catch all
expected errors in one place (PDFWorker.run does exactly this) while still
allowing callers to catch specific subclasses when they need to handle
particular failure modes differently.

The hierarchy is:

    PDFForgeError
        FileValidationError      — file doesn't exist, wrong type, too large, bad magic bytes
        PDFReadError             — file cannot be opened or is password-protected
        PDFWriteError            — output file cannot be created or written
        PDFProcessingError       — base for all tool-specific failures
            MergeError
            SplitError
            CompressError
            ConvertError
            EditError
            WatermarkError
            SecurityError
            PageNumberError
            TextExtractionError
            OCRError
            RegexExtractError
            AnalyzerError
            BatchError
        DependencyError          — a required optional library is not installed

DependencyError is separate from PDFProcessingError because it represents an
environment problem rather than a problem with the document being processed.
"""


class PDFForgeError(Exception):
    """Base class for all PDFForge-specific exceptions.

    Catching this class in the worker is sufficient to handle every expected
    error — the message can be shown directly to the user.
    """


class FileValidationError(PDFForgeError):
    """Raised when a file fails any of the pre-flight validation checks.

    This covers missing files, wrong extensions, empty files, files that
    exceed the size limit, and files whose magic bytes don't match PDF format.
    """


class PDFReadError(PDFForgeError):
    """Raised when a valid-looking PDF file cannot be opened or read.

    Common causes: the file is encrypted and no password was provided,
    the file is corrupt, or the PDF version is not supported by the library.
    """


class PDFWriteError(PDFForgeError):
    """Raised when an output file cannot be created or written to disk.

    Usually caused by a permissions problem or a full disk.
    """


class PDFProcessingError(PDFForgeError):
    """Base class for errors that occur during a specific PDF operation.

    Prefer the more specific subclasses so the error message can reference
    the operation that failed.
    """


class MergeError(PDFProcessingError):
    """Raised during the merge operation."""


class SplitError(PDFProcessingError):
    """Raised during the split operation."""


class CompressError(PDFProcessingError):
    """Raised during the compression operation."""


class ConvertError(PDFProcessingError):
    """Raised during PDF-to-image or image-to-PDF conversion."""


class EditError(PDFProcessingError):
    """Raised when page edits (rotate, delete, reorder) cannot be applied."""


class WatermarkError(PDFProcessingError):
    """Raised when a watermark cannot be applied or the watermark image is missing."""


class SecurityError(PDFProcessingError):
    """Raised when encryption or decryption fails, including wrong-password errors."""


class DependencyError(PDFForgeError):
    """Raised when a required optional library or binary is not installed.

    The exception message should include installation instructions so it can
    be shown directly in the UI (as the OCR view does with its amber banner).
    """


class PageNumberError(PDFProcessingError):
    """Raised during page number stamping."""


class TextExtractionError(PDFProcessingError):
    """Raised when text extraction fails to write its output file."""


class OCRError(PDFProcessingError):
    """Raised when PDF rendering or Tesseract OCR fails on any page."""


class RegexExtractError(PDFProcessingError):
    """Raised during pattern extraction."""


class AnalyzerError(PDFProcessingError):
    """Raised when metadata analysis or cleaning fails."""


class BatchError(PDFProcessingError):
    """Raised when the batch engine encounters an unrecoverable problem.

    Individual task failures are collected and reported in the OperationResult
    rather than raising BatchError — this exception is reserved for cases where
    the batch cannot proceed at all (e.g. empty task list).
    """


class OperationCancelled(PDFForgeError):
    """Raised from the progress callback when the user cancels an operation.

    Core functions must let this propagate untouched (never wrap it in a
    tool-specific error) so the worker can report a cancellation rather than
    a failure, and so batch runs stop instead of moving on to the next task.
    """
