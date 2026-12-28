"""Request-local workflow progress and cooperative cancellation for streamed chat."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, Lock
from typing import Literal

Stage = Literal[
    "context", "routing", "planning", "validating", "querying", "forecasting", "composing", "saving"
]
logger = logging.getLogger(__name__)


class ChatCancelled(Exception):
    """The stream has closed. Do not start another stage or save the exchange."""


class ChatProgress:
    def __init__(self, emit: Callable[[Stage], None]) -> None:
        self.emit = emit
        self.stopped = Event()
        self._lock = Lock()
        self._cancel: Callable[[], None] | None = None

    @contextmanager
    def bind(self) -> Iterator[None]:
        # LangGraph propagates the calling context to its synchronous nodes.
        token = _current.set(self)
        try:
            yield
        finally:
            _current.reset(token)

    def cancel_query(self) -> None:
        """Run off the event loop. The driver permits cancellation from a second thread."""
        with self._lock:
            if self._cancel is not None:
                try:
                    self._cancel()
                except Exception as exc:
                    logger.warning("Query cancellation failed | type=%s", type(exc).__name__)

    @contextmanager
    def watch(self, cancel: Callable[[], None]) -> Iterator[None]:
        with self._lock:
            if self.stopped.is_set():
                raise ChatCancelled
            self._cancel = cancel
        try:
            yield
        finally:
            with self._lock:
                self._cancel = None


_current: ContextVar[ChatProgress | None] = ContextVar("chat_progress", default=None)


def checkpoint(stage: Stage | None = None) -> None:
    progress = _current.get()
    if progress is None:
        return
    if progress.stopped.is_set():
        raise ChatCancelled
    if stage is not None:
        progress.emit(stage)


@contextmanager
def watch_query(cancel: Callable[[], None]) -> Iterator[None]:
    progress = _current.get()
    if progress is None:
        yield
    else:
        with progress.watch(cancel):
            yield
