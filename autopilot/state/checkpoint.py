"""SqliteSaver checkpoint factory for durable, resumable pipeline state."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver


@contextmanager
def open_saver(db_path: Path) -> Iterator[SqliteSaver]:
    """Open a SqliteSaver at ``db_path``, creating parent dirs first.

    Yields a context-managed saver; the underlying sqlite connection is
    closed on exit. ``thread_id`` (the ticket key) selects the checkpoint
    namespace at call sites.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(db_path)) as saver:
        yield saver
