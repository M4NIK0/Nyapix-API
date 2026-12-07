"""
Run blocking API calls (src.utility.*) off the UI thread.

The CLI utilities report failures through logging and return None/False; while a task runs, the error records
it logs are captured so the UI can show the reason ("Tag creation failed (Error 409)") instead of a generic message.
"""
import logging
import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

logger = logging.getLogger(__name__)

_capture = threading.local()


class _CaptureHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        errors = getattr(_capture, "errors", None)
        if errors is not None and record.levelno >= logging.ERROR:
            errors.append(record.getMessage())


def install_error_capture() -> None:
    logging.getLogger().addHandler(_CaptureHandler(logging.ERROR))


class _Signals(QObject):
    """Created in the UI thread: its slots run there (queued) whichever thread emits."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, on_done: Callable | None, on_error: Callable | None, cleanup: Callable):
        super().__init__()
        self._on_done, self._on_error, self._cleanup = on_done, on_error, cleanup
        self.done.connect(self._handle_done)
        self.failed.connect(self._handle_failed)

    @Slot(object)
    def _handle_done(self, result: Any) -> None:
        self._cleanup()
        if self._on_done is not None:
            self._on_done(result)

    @Slot(str)
    def _handle_failed(self, message: str) -> None:
        self._cleanup()
        (self._on_error or _default_error)(message)


class _Task(QRunnable):
    def __init__(self, fn: Callable, args: tuple, kwargs: dict, signals: _Signals):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = signals

    def run(self) -> None:
        _capture.errors = []
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # network errors (connection refused, timeout...) and bugs
            logger.error("Background task failed: %s", e)
            logger.debug(traceback.format_exc())
            self.signals.failed.emit(f"{type(e).__name__}: {e}")
            return
        finally:
            errors, _capture.errors = _capture.errors, None
        # Utilities return None/False on failure: report what they logged
        if result is None or result is False:
            self.signals.failed.emit("\n".join(errors) if errors else "Request failed")
        else:
            self.signals.done.emit(result)


_pending: set[_Task] = set()
_default_pool = QThreadPool.globalInstance()


def run_task(fn: Callable, *args: Any,
             on_done: Callable[[Any], None] | None = None,
             on_error: Callable[[str], None] | None = None,
             pool: QThreadPool | None = None,
             **kwargs: Any) -> None:
    """
    Run fn(*args, **kwargs) in a worker thread.
    :param on_done: Called in the UI thread with the result (when it is not None/False)
    :param on_error: Called in the UI thread with an error message (exception, or what the utility logged)
    :param pool: Thread pool to use (default: global pool)
    """
    signals = _Signals(on_done, on_error, lambda: _pending.discard(task))
    task = _Task(fn, args, kwargs, signals)
    task.setAutoDelete(False)
    _pending.add(task)
    (pool or _default_pool).start(task)


def _default_error(message: str) -> None:
    from src.gui.session import session
    session.notify(message, error=True)
