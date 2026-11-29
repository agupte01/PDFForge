"""
Batch processing — run one operation across many files in sequence.

Rather than implementing its own processing logic, the batch engine dispatches
each task to the relevant core function (compress_pdf, add_watermark, etc.).
This means batching is always consistent with the single-file tools — any fix
or improvement to an individual tool is automatically reflected in batch mode.

Progress is mapped into per-task slices so the global progress bar advances
smoothly through the queue. For a queue of N tasks, task i occupies the range
[i/N * 100, (i+1)/N * 100] of the global bar.

If `stop_on_error` is True, the batch aborts on the first failed task. By
default it continues and collects all errors so the user can review the full
picture in one pass rather than running the batch again and again.

The operation constants (OP_COMPRESS, OP_WATERMARK, etc.) are intentionally
plain strings rather than an Enum so they can be stored and retrieved from
JSON settings without extra serialisation boilerplate.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from . import OperationResult
from utils.exceptions import BatchError, OperationCancelled

OP_COMPRESS     = "compress"
OP_WATERMARK    = "watermark"
OP_PAGE_NUMBERS = "page_numbers"
OP_ENCRYPT      = "encrypt"
OP_EXTRACT_TEXT = "extract_text"


@dataclass
class BatchTask:
    """Represents a single file-operation pair in the queue.

    `settings` holds the operation-specific configuration as a plain dict
    (keys match the field names of the corresponding *Input dataclass) so the
    task can be serialised and deserialised without importing the core modules
    at definition time.

    `status` is mutated in place during the run so the UI can observe progress
    on individual tasks.
    """
    file: Path
    operation: str
    settings: Any          # dict of operation-specific parameters
    output_dir: Path
    status: str = "pending"   # pending | running | done | error
    error_msg: str = ""


@dataclass
class BatchInput:
    """The full list of tasks to process."""
    tasks: list = field(default_factory=list)
    stop_on_error: bool = False


def run_batch(inputs: BatchInput, progress_cb: Callable) -> OperationResult:
    """Process all tasks in the queue sequentially, reporting combined progress.

    Each task's status field is updated as it moves through the pipeline so
    the UI list view can reflect the current state in real time.

    The result's `extra` dict contains:
      - completed: int          — number of tasks that finished successfully
      - failed: int             — number of tasks that raised an exception
      - task_results: list      — one OperationResult per task (success or failure)
      - tasks: list[BatchTask]  — the mutated task list (statuses updated)

    Raises:
        BatchError: if the task list is empty.
    """
    if not inputs.tasks:
        raise BatchError("No tasks to process.")

    total = len(inputs.tasks)
    completed = 0
    failed = 0
    task_results: list[OperationResult] = []
    used_outputs: set = set()   # guards against two inputs with the same stem overwriting each other

    for i, task in enumerate(inputs.tasks):
        if task.status == "cancelled":
            continue

        task.status = "running"

        # Calculate the global progress slice for this task
        start_pct = int(i / total * 100)
        end_pct   = int((i + 1) / total * 100)

        def sub_progress(pct: int, msg: str, _s=start_pct, _e=end_pct):
            """Map per-task progress [0, 100] into the global slice [start, end]."""
            mapped = _s + int(pct * (_e - _s) / 100)
            progress_cb(mapped, f"[{i+1}/{total}] {task.file.name}: {msg}")

        progress_cb(start_pct, f"Starting {task.file.name}…")

        try:
            result = _dispatch(task, sub_progress, used_outputs)
            task.status = "done"
            completed += 1
            task_results.append(result)
        except OperationCancelled:
            # Stop the whole batch rather than recording a failure and moving on.
            task.status = "cancelled"
            raise
        except Exception as e:
            task.status = "error"
            task.error_msg = str(e)
            failed += 1
            task_results.append(OperationResult(
                success=False,
                error=str(e),
                message=f"Failed: {task.file.name}",
            ))
            if inputs.stop_on_error:
                break

    progress_cb(100, f"Batch done — {completed} succeeded, {failed} failed.")
    return OperationResult(
        success=failed == 0,
        message=f"Batch complete: {completed}/{total} tasks succeeded.",
        extra={
            "completed": completed,
            "failed": failed,
            "task_results": task_results,
            "tasks": inputs.tasks,
        },
    )


def _out_path(task: BatchTask, name: str, used: set) -> Path:
    """Build an output path in the task's output dir, de-duplicated within this batch."""
    candidate = task.output_dir / name
    stem, suffix = candidate.stem, candidate.suffix
    n = 2
    while candidate in used:
        candidate = task.output_dir / f"{stem}_{n}{suffix}"
        n += 1
    used.add(candidate)
    return candidate


def _dispatch(task: BatchTask, progress_cb: Callable, used: Optional[set] = None) -> OperationResult:
    """Route a single task to the appropriate core function.

    Imports are deferred to inside the function to avoid circular dependencies
    and to keep startup time down (core modules import their PDF libraries only
    when they are actually needed).

    Raises:
        BatchError: for unknown operation keys.
    """
    op = task.operation
    if used is None:
        used = set()

    if op == OP_COMPRESS:
        from core.pdf_compress import compress_pdf, CompressInput
        settings = task.settings
        out = _out_path(task, f"{task.file.stem}_compressed.pdf", used)
        inp = CompressInput(file=task.file, output=out, level=settings.get("level", 3))
        return compress_pdf(inp, progress_cb)

    elif op == OP_WATERMARK:
        from core.pdf_watermark import add_watermark, WatermarkInput
        s = task.settings
        out = _out_path(task, f"{task.file.stem}_watermarked.pdf", used)
        inp = WatermarkInput(
            file=task.file, output=out,
            mode=s.get("mode", "text"),
            text=s.get("text", "CONFIDENTIAL"),
            position=s.get("position", "center"),
            opacity=s.get("opacity", 0.3),
            font_size=s.get("font_size", 48),
        )
        return add_watermark(inp, progress_cb)

    elif op == OP_PAGE_NUMBERS:
        from core.pdf_page_numbers import add_page_numbers, PageNumberInput
        s = task.settings
        out = _out_path(task, f"{task.file.stem}_numbered.pdf", used)
        inp = PageNumberInput(
            file=task.file, output=out,
            fmt=s.get("fmt", "n"),
            position=s.get("position", "bottom_center"),
            start_number=s.get("start_number", 1),
        )
        return add_page_numbers(inp, progress_cb)

    elif op == OP_EXTRACT_TEXT:
        from core.pdf_text_extract import extract_text, TextExtractionInput
        out = _out_path(task, f"{task.file.stem}.txt", used)
        inp = TextExtractionInput(file=task.file, output=out)
        return extract_text(inp, progress_cb)

    elif op == OP_ENCRYPT:
        from core.pdf_security import process_security, SecurityInput
        s = task.settings
        out = _out_path(task, f"{task.file.stem}_encrypted.pdf", used)
        inp = SecurityInput(
            file=task.file, output=out,
            mode="encrypt",
            user_password=s.get("user_password", ""),
            owner_password=s.get("owner_password", ""),
        )
        return process_security(inp, progress_cb)

    else:
        raise BatchError(f"Unknown operation: '{op}'")
