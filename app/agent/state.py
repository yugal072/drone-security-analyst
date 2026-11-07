"""State definition and evidence accumulation reducers for the LangGraph Analyst Agent."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

# Workflow-level safety bounds
MAX_TOOL_ITERATIONS: int = 5


def merge_evidence(
    existing: dict[str, list[str]] | None,
    incoming: dict[str, list[str]] | None,
) -> dict[str, list[str]]:
    """Reducer that merges evidence registries without losing earlier entries or creating duplicates."""
    base: dict[str, set[str]] = {
        "frame_ids": set(),
        "track_ids": set(),
        "alert_ids": set(),
        "analysis_ids": set(),
        "detection_ids": set(),
    }

    if existing:
        for k, items in existing.items():
            if k in base and isinstance(items, (list, set, tuple)):
                base[k].update(str(x) for x in items if x)

    if incoming:
        for k, items in incoming.items():
            if k in base and isinstance(items, (list, set, tuple)):
                base[k].update(str(x) for x in items if x)

    return {k: sorted(list(v)) for k, v in base.items()}


def append_errors(
    existing: list[str] | None,
    incoming: list[str] | str | None,
) -> list[str]:
    """Reducer that appends errors or warnings without overwriting previous errors."""
    res = list(existing or [])
    if incoming is None:
        return res
    if isinstance(incoming, str):
        if incoming not in res:
            res.append(incoming)
    elif isinstance(incoming, (list, tuple, set)):
        for err in incoming:
            s_err = str(err)
            if s_err not in res:
                res.append(s_err)
    return res


class AgentState(TypedDict):
    """Execution state for the Drone Security Analyst Agent."""

    # Multi-turn conversation messages with the standard LangGraph add_messages reducer
    messages: Annotated[list[AnyMessage], add_messages]

    # Explicit focus mission ID (e.g. 'MISSION-001')
    mission_id: str | None

    # Number of model invocations executed in current workflow run
    iteration_count: int

    # Structured registry of verified evidence collected by read-only tools
    evidence_refs: Annotated[dict[str, list[str]], merge_evidence]

    # Non-fatal warnings and tool error messages collected during execution
    errors: Annotated[list[str], append_errors]

