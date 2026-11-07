"""StateGraph assembly, node functions, and deterministic evidence guards for the Analyst Agent."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.agent.checkpointer import get_sqlite_checkpointer
from app.agent.model import get_agent_model
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState, MAX_TOOL_ITERATIONS
from app.agent.tools import ALL_TOOLS

# Regular expressions recognizing valid surveillance identifiers
RE_FRAME_ID = re.compile(r"\bFRAME-\d{3,}\b")
RE_ALERT_ID = re.compile(r"\bMISSION-[^|\s]+(?:\|[^|\s]+)+\b")
# Matches both pure analysis IDs (e.g. VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1)
# and composite detection IDs (e.g. VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1)
RE_VLM_IDENTIFIER = re.compile(r"\bVLM-[a-f0-9]{12}[^\s,\]\)\"']*\b")


def analyst_node(state: AgentState, model: Any) -> dict[str, Any]:
    """Invoke the Gemini chat model with tool bindings and increment the iteration counter."""
    messages = list(state.get("messages", []))

    # Prepend system instruction if not already present
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=SYSTEM_PROMPT)] + messages

    response = model.invoke(messages)
    curr_iter = state.get("iteration_count", 0) + 1

    return {
        "messages": [response],
        "iteration_count": curr_iter,
    }


def collect_tool_evidence_node(state: AgentState) -> dict[str, Any]:
    """Inspect recent ToolMessages, extract structured evidence provenance, and register in state."""
    messages = state.get("messages", [])
    new_evidence: dict[str, list[str]] = {
        "frame_ids": [],
        "track_ids": [],
        "alert_ids": [],
        "analysis_ids": [],
        "detection_ids": [],
    }
    errors: list[str] = []

    # Look backwards through messages to find the most recent block of ToolMessages
    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            break

        # Tool content is serialized JSON or string
        content = msg.content
        if isinstance(content, str):
            try:
                data = json.loads(content)
            except Exception:
                data = None
        elif isinstance(content, dict):
            data = content
        else:
            data = None

        if isinstance(data, dict):
            if "error" in data and data["error"]:
                errors.append(str(data["error"]))

            prov = data.get("evidence_provenance")
            if isinstance(prov, dict):
                for key in ("frame_ids", "track_ids", "alert_ids", "analysis_ids", "detection_ids"):
                    items = prov.get(key, [])
                    if isinstance(items, (list, tuple, set)):
                        new_evidence[key].extend(str(x) for x in items if x)

    return {
        "evidence_refs": new_evidence,
        "errors": errors,
    }


def conditional_router(state: AgentState) -> Literal["tool_node", "final_guard_node"]:
    """Determine whether to execute tools or route to the deterministic final guard."""
    messages = state.get("messages", [])
    curr_iter = state.get("iteration_count", 0)

    # Hard safety cutoff: prevent infinite tool-calling loops
    if curr_iter >= MAX_TOOL_ITERATIONS:
        return "final_guard_node"

    if not messages:
        return "final_guard_node"

    last_msg = messages[-1]
    # Check if the model emitted any tool calls
    if isinstance(last_msg, AIMessage) and getattr(last_msg, "tool_calls", None):
        return "tool_node"

    return "final_guard_node"


def _extract_text_content(content: Any) -> str:
    """Normalize message content to a plain string whether it's str or a list of content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and "text" in part:
                parts.append(str(part["text"]))
            elif hasattr(part, "text"):
                parts.append(str(part.text))
        return " ".join(parts)
    return str(content or "")


def final_guard_node(state: AgentState) -> dict[str, Any]:
    """Deterministically audit cited evidence in the model's final response against the evidence registry."""
    messages = state.get("messages", [])
    curr_iter = state.get("iteration_count", 0)
    registry = state.get("evidence_refs", {})

    known_frames = set(registry.get("frame_ids", []))
    known_alerts = set(registry.get("alert_ids", []))
    known_analyses = set(registry.get("analysis_ids", []))
    known_detections = set(registry.get("detection_ids", []))
    known_vlm_identifiers = known_analyses | known_detections

    if not messages:
        return {"messages": [AIMessage(content="No response generated.")]}

    last_msg = messages[-1]
    raw_content = last_msg.content if isinstance(last_msg, AIMessage) else ""
    content = _extract_text_content(raw_content)

    # If the model hit max iterations while still attempting tool calls, construct a safe synthesis
    if curr_iter >= MAX_TOOL_ITERATIONS and isinstance(last_msg, AIMessage) and getattr(last_msg, "tool_calls", None):
        summary_lines = [
            "I reached the maximum allowable investigation rounds (5 tool calls) for safety.",
            "Here is the verified evidence gathered so far:",
            f"- Verified Frame IDs: {', '.join(sorted(known_frames)) or 'None'}",
            f"- Verified Alerts: {', '.join(sorted(known_alerts)) or 'None'}",
            f"- Verified VLM Analyses/Detections: {', '.join(sorted(known_vlm_identifiers)) or 'None'}",
            "Please ask a more specific follow-up question if you need deeper details on any specific record.",
        ]
        return {
            "messages": [AIMessage(content="\n".join(summary_lines))],
            "errors": ["Workflow reached MAX_TOOL_ITERATIONS limit."],
        }

    # Deterministic audit of cited identifiers
    cited_frames = set(RE_FRAME_ID.findall(content))
    unverified_frames = cited_frames - known_frames

    cited_alerts = set(RE_ALERT_ID.findall(content))
    unverified_alerts = cited_alerts - known_alerts

    # Match all VLM identifiers (both analysis IDs and composite detection IDs)
    cited_vlm = set(RE_VLM_IDENTIFIER.findall(content))
    unverified_vlm = cited_vlm - known_vlm_identifiers

    unverified_all = unverified_frames | unverified_alerts | unverified_vlm

    if unverified_all:
        warning_block = (
            f"\n\n> [!WARNING]\n"
            f"> Deterministic Grounding Audit: The following cited identifier(s) were NOT verified "
            f"in the tool retrieval registry during this investigation: {', '.join(sorted(unverified_all))}."
        )
        guarded_content = content + warning_block
        return {
            "messages": [AIMessage(content=guarded_content)],
            "errors": [f"Unverified citations detected: {sorted(unverified_all)}"],
        }

    # If raw content was a list of blocks, normalize to plain string for clean downstream display
    if isinstance(raw_content, list):
        return {"messages": [AIMessage(content=content)]}

    return {}


def create_analyst_agent(
    model_name: str | None = None,
    api_key: str | None = None,
    checkpointer: Any | None = None,
    custom_model: Any | None = None,
) -> Any:
    """Assemble and compile the Drone Security Analyst LangGraph StateGraph.

    Architecture:
        START -> analyst_node -> conditional_router
                 |-> tool_node -> collect_tool_evidence -> analyst_node
                 |-> final_guard_node -> END
    """
    if custom_model is not None:
        model = custom_model
    else:
        raw_model = get_agent_model(model_name=model_name, api_key=api_key)
        model = raw_model.bind_tools(ALL_TOOLS)

    tool_node = ToolNode(ALL_TOOLS)

    workflow = StateGraph(AgentState)

    workflow.add_node("analyst_node", lambda s: analyst_node(s, model))
    workflow.add_node("tool_node", tool_node)
    workflow.add_node("collect_tool_evidence", collect_tool_evidence_node)
    workflow.add_node("final_guard_node", final_guard_node)

    workflow.add_edge(START, "analyst_node")

    workflow.add_conditional_edges(
        "analyst_node",
        conditional_router,
        {
            "tool_node": "tool_node",
            "final_guard_node": "final_guard_node",
        },
    )

    workflow.add_edge("tool_node", "collect_tool_evidence")
    workflow.add_edge("collect_tool_evidence", "analyst_node")
    workflow.add_edge("final_guard_node", END)

    resolved_checkpointer = checkpointer if checkpointer is not None else get_sqlite_checkpointer()
    return workflow.compile(checkpointer=resolved_checkpointer)

