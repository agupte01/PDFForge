"""
Background worker infrastructure.

Two classes cover the complete threading story for PDFForge:

  PDFWorker   — a QObject that runs a single core function on a background thread.
                It emits progress/finished/error signals that are automatically
                delivered back to the main thread via Qt's queued connection
                mechanism, so view slots never need mutexes or explicit thread
                marshalling.

  WorkerManager — a lifecycle manager that creates, starts, monitors, and cleans
                  up a PDFWorker + QThread pair. Views hold one WorkerManager
                  instance and call `start()` whenever the user triggers an
                  operation. The manager guards against double-starts, hooks
                  into the ProgressOverlay, and nulls out the worker and thread
                  references when the operation finishes so they can be garbage
                  collected promptly.

The threading pattern used here is "move to thread" (QObject.moveToThread)
rather than subclassing QThread. The Qt documentation explicitly recommends
this approach because it keeps the QThread's run() method clean and makes
signal connections work correctly without any manual cross-thread dispatch.
"""

import logging
import traceback
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from .exceptions import PDFForgeError

logger = logging.getLogger(__name__)


class PDFWorker(QObject):
    """Wraps a core function so it can run safely on a background thread.

    Accepts a callable `func` and its `inputs` object. When `run()` is called
    (by the QThread's started signal), it invokes func(inputs, emit_progress)
    and emits `finished` or `error` depending on the outcome.

    The `_emit_progress` callback checks `isInterruptionRequested()` on the
    current thread before each emission, which is how cancellation propagates
    from the UI into the running operation.
    """

    progress = pyqtSignal(int, str)   # (percentage 0–100, status message)
    finished = pyqtSignal(object)     # OperationResult on success
    error    = pyqtSignal(str)        # error message on failure

    def __init__(self, func: Callable, inputs):
        super().__init__()
        self._func = func
        self._inputs = inputs
        self._cancelled = False

    def run(self):
        """Execute the core function and emit the appropriate result signal.

        PDFForgeError is caught separately so we can emit the user-facing
        message directly. Other exceptions are logged with a full traceback
        before the error signal is emitted, since they represent unexpected
        bugs rather than anticipated user errors.
        """
        try:
            result = self._func(self._inputs, self._emit_progress)
            self.finished.emit(result)
        except PDFForgeError as e:
            self.error.emit(str(e))
        except Exception as e:
            logger.exception("Unexpected error in worker")
            self.error.emit(f"Unexpected error: {e}")

    def _emit_progress(self, pct: int, msg: str):
        """Called by core functions to report incremental progress.

        If the thread has been asked to stop (via WorkerManager.cancel()),
        this raises PDFForgeError to interrupt the operation at the next
        progress checkpoint. Core functions should not catch PDFForgeError
        in their inner loops so the cancellation propagates immediately.
        """
        if QThread.currentThread().isInterruptionRequested():
            raise PDFForgeError("Operation cancelled by user.")
        self.progress.emit(pct, msg)


class WorkerManager:
    """Manages the lifecycle of one PDFWorker + QThread pair.

    Views create one instance and reuse it across multiple operations.
    The manager prevents a second operation from starting while one is already
    running, ensuring the UI stays consistent.

    The optional `overlay` is a ProgressOverlay widget that the manager shows
    at the start of each operation and hides when it completes.
    """

    def __init__(self, overlay=None):
        self._thread: Optional[QThread] = None
        self._worker: Optional[PDFWorker] = None
        self._overlay = overlay

    def set_overlay(self, overlay):
        """Assign or replace the ProgressOverlay after construction."""
        self._overlay = overlay

    def is_running(self) -> bool:
        """Return True if a worker thread is currently active."""
        return self._thread is not None and self._thread.isRunning()

    def start(
        self,
        func: Callable,
        inputs,
        title: str = "Processing...",
        cancellable: bool = False,
        on_progress: Optional[Callable] = None,
        on_finished: Optional[Callable] = None,
        on_error: Optional[Callable] = None,
    ) -> Optional[PDFWorker]:
        """Create and start a worker for the given function and inputs.

        Returns the PDFWorker instance so callers can connect additional signals
        if needed. Returns None without starting anything if a worker is already
        running.

        Signal connection order:
          1. Internal cleanup connections (quit thread, delete objects).
          2. Caller-provided callbacks.
          3. Overlay connections (progress forwarding, show/hide).

        The cleanup connections use Qt's default auto-connection, which is
        QueuedConnection across threads — exactly what we need here.
        """
        if self.is_running():
            return None

        self._worker = PDFWorker(func, inputs)
        self._thread = QThread()
        self._worker.moveToThread(self._thread)

        # Wire up the standard lifecycle: thread start triggers run(),
        # completion/error quit the thread, and the thread's finish cleans up objects.
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)

        if on_progress:
            self._worker.progress.connect(on_progress)
        if on_finished:
            self._worker.finished.connect(on_finished)
        if on_error:
            self._worker.error.connect(on_error)

        if self._overlay:
            self._worker.progress.connect(
                lambda pct, msg: self._overlay.update_progress(pct, msg)
            )
            self._overlay.show_operation(title, cancellable)
            if cancellable:
                self._overlay.cancel_requested.connect(self.cancel)

        self._thread.start()
        return self._worker

    def cancel(self):
        """Request thread interruption, which core functions detect via _emit_progress."""
        if self._thread and self._thread.isRunning():
            self._thread.requestInterruption()

    def _on_done(self, result):
        """Hide the overlay and clear references when a worker finishes successfully."""
        if self._overlay:
            self._overlay.hide_operation()
        self._thread = None
        self._worker = None

    def _on_error(self, msg: str):
        """Hide the overlay and clear references when a worker reports an error."""
        if self._overlay:
            self._overlay.hide_operation()
        self._thread = None
        self._worker = None
