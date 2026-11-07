"""SQLite Checkpointer setup and lifecycle management for LangGraph conversational memory."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Generator
from langgraph.checkpoint.sqlite import SqliteSaver

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHECKPOINT_DB = PROJECT_ROOT / "data" / "agent_checkpoints.sqlite"


def get_sqlite_checkpointer(
    db_path: str | Path | None = None,
) -> SqliteSaver:
    """Initialize a dedicated SQLite checkpointer for LangGraph conversation threads.

    Design Notes:
    - Dedicated Storage: Kept in data/agent_checkpoints.sqlite, completely separated from
      the surveillance evidence store (data/drone_security.db).
    - Thread Persistence: Conversations under the same thread_id survive process restarts.
    - Concurrency Scope: SqliteSaver is optimized for local single-user desktop prototypes.
      A distributed production service would use PostgresSaver or similar.
    """
    path = Path(db_path or DEFAULT_CHECKPOINT_DB).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)

    # Use check_same_thread=False for multi-threaded/async runtime safety
    conn = sqlite3.connect(str(path), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    checkpointer.setup()
    return checkpointer

