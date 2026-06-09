"""Operator kill switch: a STOP sentinel file plus a SIGINT trap.

The :class:`MultiTicketScheduler` checks :meth:`triggered` at each ticket
boundary; when set it stops admitting new tickets, lets in-flight subgraphs
checkpoint, and exits cleanly so the batch resumes from the SqliteSaver on
the next launch. The SIGINT handler only sets a flag — it never raises
mid-node, so a node's checkpoint is never corrupted by a half-written write.
"""

from __future__ import annotations

import signal
from pathlib import Path
from types import FrameType, TracebackType


class KillSwitch:
    """A graceful stop trigger: STOP-file sentinel and/or a trapped SIGINT."""

    def __init__(self, *, stop_file: Path) -> None:
        self._stop_file = stop_file
        self._signalled = False
        self._installed = False
        self._prior_handler: signal.Handlers | object | None = None

    def triggered(self) -> bool:
        """True when a SIGINT was trapped or the STOP sentinel exists."""
        return self._signalled or self._stop_file.exists()

    def request_stop(self) -> None:
        """Programmatic stop: write the STOP sentinel (creating parent dirs)."""
        self._stop_file.parent.mkdir(parents=True, exist_ok=True)
        self._stop_file.write_text("stop", encoding="utf-8")

    def _handle_sigint(self, _signum: int, _frame: FrameType | None) -> None:
        """SIGINT trap: flag only — never raise, so in-flight nodes finish cleanly."""
        self._signalled = True

    def install_sigint(self) -> None:
        """Trap SIGINT, remembering the prior handler. Idempotent."""
        if self._installed:
            return
        self._prior_handler = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, self._handle_sigint)
        self._installed = True

    def teardown(self) -> None:
        """Restore the prior SIGINT handler. Idempotent."""
        if not self._installed:
            return
        if self._prior_handler is not None:
            signal.signal(signal.SIGINT, self._prior_handler)  # type: ignore[arg-type]
        self._installed = False
        self._prior_handler = None

    def __enter__(self) -> KillSwitch:
        self.install_sigint()
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        self.teardown()
