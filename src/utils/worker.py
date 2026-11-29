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
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from .exceptions import PDFForgeError, OperationCancelled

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
        name = getattr(self._func, "__name__", repr(self._func))
        logger.info("Operation %s started", name)
        try:
            result = self._func(self._inputs, self._emit_progress)
            logger.info("Operation %s finished", name)
            self.finished.emit(result)
        except OperationCancelled as e:
            logger.info("Operation %s cancelled", name)
            self.error.emit(str(e))
        except PDFForgeError as e:
            logger.warning("Operation %s failed: %s", name, e)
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
            raise OperationCancelled("Operation cancelled by user.")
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
        self._running = False
        self._cancel_connected = False
        # (thread, worker) pairs whose result has arrived but whose thread may
        # still be winding down; kept alive until each thread reports finished.
        self._live: list = []

    def set_overlay(self, overlay):
        """Assign or replace the ProgressOverlay after construction."""
        self._overlay = overlay

    def is_running(self) -> bool:
        """Return True while an operation is in progress.

        Uses an explicit flag rather than QThread.isRunning() because the
        thread keeps running briefly after the result signal is delivered.
        """
        return self._running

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

        Lifetime: the manager keeps Python references to both the QThread and
        the worker until the thread's own `finished` signal fires. Dropping the
        QThread reference earlier (e.g. when the worker's result arrives) lets
        Python destroy a QThread that is still running, which makes Qt abort
        the whole process ("QThread: Destroyed while thread is still running").
        """
        if self.is_running():
            return None

        self._running = True
        worker = PDFWorker(func, inputs)
        thread = QThread()
        worker.moveToThread(thread)
        self._worker, self._thread = worker, thread
        self._live.append((thread, worker))

        thread.started.connect(worker.run)
        worker.finished.connect(self._on_done)
        worker.error.connect(self._on_done)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(lambda t=thread, w=worker: self._release(t, w))

        if on_progress:
            worker.progress.connect(on_progress)
        if on_finished:
            worker.finished.connect(on_finished)
        if on_error:
            worker.error.connect(on_error)

        if self._overlay:
            worker.progress.connect(self._overlay.update_progress)
            self._overlay.show_operation(title, cancellable)
            if cancellable and not self._cancel_connected:
                self._overlay.cancel_requested.connect(self.cancel)
                self._cancel_connected = True

        thread.start()
        return worker

    def cancel(self):
        """Request thread interruption, which core functions detect via _emit_progress."""
        if self._running and self._thread is not None and self._thread.isRunning():
            self._thread.requestInterruption()

    def wait(self, msecs: int = 5000) -> bool:
        """Block until the current thread exits (used on application shutdown)."""
        if self._thread is not None:
            return self._thread.wait(msecs)
        return True

    def _on_done(self, _result=None):
        """Result delivered: hide the overlay and release the caller.

        Thread/worker references are intentionally kept until
        _release so the QThread is never destroyed while running.
        """
        if self._overlay:
            self._overlay.hide_operation()
        if self._cancel_connected and self._overlay:
            try:
                self._overlay.cancel_requested.disconnect(self.cancel)
            except TypeError:
                pass
            self._cancel_connected = False
        self._running = False

    def _release(self, thread: QThread, worker: PDFWorker):
        """A thread's event loop has exited; now it is safe to drop references."""
        self._live = [(t, w) for (t, w) in self._live if t is not thread]
        if self._thread is thread:
            self._thread = None
            self._worker = None
        # The worker is Python-owned and is freed when its last reference
        # goes; calling deleteLater on it would be a no-op because its thread
        # no longer runs an event loop.
        del worker
        thread.deleteLater()
