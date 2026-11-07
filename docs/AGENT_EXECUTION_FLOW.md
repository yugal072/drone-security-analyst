# Analyst Agent Execution Flow

This document explains exactly how the Drone Security Analyst Agent works, both when it is **built (graph construction)** and when it **runs (runtime execution)**.

Whether you are new to LangGraph or debugging a live query, this guide breaks down every step into plain English, referencing the actual Python source code in [`app/agent/graph.py`](../app/agent/graph.py), [`app/agent/state.py`](../app/agent/state.py), and [`scripts/run_agent.py`](../scripts/run_agent.py).

---

## 1. Graph Structure vs. Graph State

Before looking at diagrams, it is essential to understand the fundamental difference between **Graph Structure** and **Graph State** in LangGraph:

| Concept | What It Is | Analogy | In This Project |
|---|---|---|---|
| **Graph Structure** (The Blueprint) | The static network of nodes (functions) and edges (connections). It is defined once in code and compiled into an executable engine. It does not contain any user question or data. | The plumbing pipes, valves, and water heaters installed in a house. | Defined in [`create_analyst_agent`](../app/agent/graph.py#L193) using `StateGraph(AgentState)`, `workflow.add_node()`, and `workflow.add_edge()`. |
| **Graph State** (The Data Payload) | A structured Python dictionary ([`AgentState`](../app/agent/state.py#L58)) that flows through the nodes. Each node inspects the current state, does work, and returns state updates that are merged using **reducers**. | The water flowing through the pipes at any given moment. | Contains `messages`, `mission_id`, `iteration_count`, `evidence_refs`, and `errors`. |

---

## 2. Stage A: Graph Construction (How the Agent is Built)

Graph construction happens **once** when the application starts up (e.g., when you launch `python scripts/run_agent.py`). It builds the executable state machine.

### The Construction Process Step-by-Step

All graph construction is implemented in the factory function [`create_analyst_agent`](../app/agent/graph.py#L193):

```python
# app/agent/graph.py line 193
def create_analyst_agent(
    model_name: str | None = None,
    api_key: str | None = None,
    checkpointer: Any | None = None,
    custom_model: Any | None = None,
) -> Any:
```

Here is what happens during this assembly process:

1. **Model & Tool Preparation** ([lines 206–212](../app/agent/graph.py#L206-L212)):
   - Initializes the Gemini chat model via [`get_agent_model()`](../app/agent/model.py#L11).
   - Binds the 7 read-only retrieval tools ([`ALL_TOOLS`](../app/agent/tools.py#L377)) to the model using `raw_model.bind_tools(ALL_TOOLS)`. This gives the LLM the JSON schemas of each tool so it knows what tools exist and what parameters they require.
   - Instantiates LangGraph's prebuilt `ToolNode(ALL_TOOLS)` to execute any tool calls the model emits.

2. **Initializing the StateGraph** ([line 214](../app/agent/graph.py#L214)):
   ```python
   workflow = StateGraph(AgentState)
   ```
   This creates an empty graph schema parameterized by the [`AgentState`](../app/agent/state.py#L58) TypedDict. LangGraph now knows what data schema will flow through the graph and which reducer functions to apply.

3. **Registering the Nodes** ([lines 216–219](../app/agent/graph.py#L216-L219)):
   ```python
   workflow.add_node("analyst_node", lambda s: analyst_node(s, model))
   workflow.add_node("tool_node", tool_node)
   workflow.add_node("collect_tool_evidence", collect_tool_evidence_node)
   workflow.add_node("final_guard_node", final_guard_node)
   ```
   Four distinct processing stations are added to the graph. Each node has a unique string name and an underlying Python callable.

4. **Defining the Entry Point** ([line 221](../app/agent/graph.py#L221)):
   ```python
   workflow.add_edge(START, "analyst_node")
   ```
   Tells LangGraph that whenever this graph is invoked, execution **must always start** at `analyst_node`.

5. **Adding Conditional Routing** ([lines 223–230](../app/agent/graph.py#L223-L230)):
   ```python
   workflow.add_conditional_edges(
       "analyst_node",
       conditional_router,
       {
           "tool_node": "tool_node",
           "final_guard_node": "final_guard_node",
       },
   )
   ```
   After `analyst_node` finishes, LangGraph calls [`conditional_router(state)`](../app/agent/graph.py#L90). If the router returns `"tool_node"`, execution routes to `tool_node`. If it returns `"final_guard_node"`, execution routes to `final_guard_node`.

6. **Adding Fixed Edges** ([lines 232–234](../app/agent/graph.py#L232-L234)):
   ```python
   workflow.add_edge("tool_node", "collect_tool_evidence")
   workflow.add_edge("collect_tool_evidence", "analyst_node")
   workflow.add_edge("final_guard_node", END)
   ```
   - From `tool_node`, the flow **always** moves forward to `collect_tool_evidence`.
   - From `collect_tool_evidence`, the flow **always loops back** to `analyst_node` so the model can inspect the newly retrieved evidence.
   - From `final_guard_node`, the flow **always terminates** at `END`.

7. **Compiling with Checkpointer** ([lines 236–237](../app/agent/graph.py#L236-L237)):
   ```python
   resolved_checkpointer = checkpointer if checkpointer is not None else get_sqlite_checkpointer()
   return workflow.compile(checkpointer=resolved_checkpointer)
   ```
   Validates graph connectivity and binds the SQLite checkpointer ([`SqliteSaver`](../app/agent/checkpointer.py#L14)). It returns a `CompiledStateGraph` ready for execution.

---

### Diagram 1: Graph Construction Architecture

This diagram visualizes how the components are assembled into the compiled workflow object.

```mermaid
flowchart TD
    subgraph DEFINE ["1. Graph Definition (create_analyst_agent)"]
        STATE["AgentState Schema<br/>(messages, mission_id, iteration_count, evidence_refs, errors)"]
        SG["StateGraph(AgentState)"]
        STATE --> SG
    end

    subgraph NODES ["2. Node Registration (.add_node)"]
        N1["'analyst_node'<br/>analyst_node(state, model)"]
        N2["'tool_node'<br/>ToolNode(ALL_TOOLS)"]
        N3["'collect_tool_evidence'<br/>collect_tool_evidence_node(state)"]
        N4["'final_guard_node'<br/>final_guard_node(state)"]
        SG --> N1
        SG --> N2
        SG --> N3
        SG --> N4
    end

    subgraph EDGES ["3. Edge & Route Wiring (.add_edge / .add_conditional_edges)"]
        E_START["START -> 'analyst_node'"]
        E_COND["'analyst_node' -> conditional_router -> ('tool_node' | 'final_guard_node')"]
        E_TOOL["'tool_node' -> 'collect_tool_evidence'"]
        E_LOOP["'collect_tool_evidence' -> 'analyst_node'"]
        E_END["'final_guard_node' -> END"]
    end

    N1 --> E_START
    N1 --> E_COND
    N2 --> E_TOOL
    N3 --> E_LOOP
    N4 --> E_END

    subgraph COMPILE ["4. Compilation (.compile)"]
        CP[("SqliteSaver Checkpointer<br/>(data/agent_checkpoints.sqlite)")]
        COMPILED["CompiledStateGraph<br/>(Runnable Agent Instance)"]
        EDGES --> COMPILED
        CP -->|Attaches to| COMPILED
    end
```

---

## 3. Stage B: Runtime Execution (How a Question is Processed)

Once compiled, the agent waits for a user question. When an operator runs:

```powershell
python scripts/run_agent.py --mission-id MISSION-001 --question "What vehicles entered the gate?"
```

[`run_turn`](../scripts/run_agent.py#L78) invokes the compiled graph with an initial payload:

```python
config = {"configurable": {"thread_id": thread_id}}
initial_input = {
    "messages": [HumanMessage(content=user_query)],
    "mission_id": mission_id,
    "iteration_count": 0,
    "evidence_refs": {},
    "errors": [],
}
result = agent.invoke(initial_input, config=config)
```

---

### Diagram 2: Runtime Execution Flow

This diagram shows the runtime journey of a user request as it transitions between nodes, calls database tools, collects evidence, and verifies citations.

```mermaid
flowchart TD
    START([START]) --> N_ANALYST["1. analyst_node<br/>- Prepends SYSTEM_PROMPT if needed<br/>- Calls Gemini Chat Model<br/>- Increments iteration_count (+1)"]
    
    N_ANALYST --> ROUTER{"conditional_router<br/>Check state conditions"}
    
    ROUTER -->|"Has tool_calls AND<br/>iteration_count < 5"| N_TOOLS["2. tool_node (ToolNode)<br/>- Executes requested DB tools<br/>- Produces ToolMessage(s)"]
    
    N_TOOLS --> N_EVIDENCE["3. collect_tool_evidence<br/>- Scans recent ToolMessages<br/>- Extracts evidence_provenance<br/>- Updates evidence_refs & errors"]
    
    N_EVIDENCE -->|"Loop back with<br/>ToolMessages in history"| N_ANALYST
    
    ROUTER -->|"No tool_calls (final answer formulated)<br/>OR iteration_count >= 5 (safety limit)"| N_GUARD["4. final_guard_node<br/>- Scans answer for FRAME-, MISSION-, VLM- IDs<br/>- Compares against evidence_refs<br/>- Appends warning if citation unverified<br/>- Synthesizes fallback if limit hit"]
    
    N_GUARD --> FINISH([END])

    subgraph PERSISTENCE ["Automatic State Persistence (Checkpointer)"]
        CP[("data/agent_checkpoints.sqlite<br/>Keyed by thread_id")]
        CP -.->|Loads prior state| START
        N_ANALYST -.->|Saves turn state| CP
        N_EVIDENCE -.->|Saves evidence state| CP
        N_GUARD -.->|Saves completed state| CP
    end
```

---

## 4. Deep Dive: The 4 Graph Nodes Explained

Here is an exhaustive breakdown of each node in the graph, explained in plain English.

---

### Node 1: `analyst_node`
- **Location:** [`app/agent/graph.py` lines 27–42](../app/agent/graph.py#L27-L42)
- **Why it exists:** This is the "brain" of the agent. It gives the Gemini language model access to the conversation history and system instructions so the model can reason about what evidence it needs or formulate an answer.
- **Input received:** The full `AgentState` dictionary. Specifically reads `state["messages"]` and `state["iteration_count"]`.
- **What it does:**
  1. Checks if the first message is a `SystemMessage`. If not, it prepends [`SYSTEM_PROMPT`](../app/agent/prompts.py#L3) to enforce strict grounding guidelines.
  2. Invokes the Gemini model (`model.invoke(messages)`).
  3. Increments the iteration counter: `curr_iter = state.get("iteration_count", 0) + 1`.
- **Output / State update produced:**
  ```python
  {
      "messages": [response],          # AIMessage (appended via add_messages reducer)
      "iteration_count": curr_iter,    # Updated integer counter
  }
  ```

---

### Node 2: `tool_node`
- **Location:** LangGraph built-in [`ToolNode(ALL_TOOLS)`](../app/agent/graph.py#L212), tools implemented in [`app/agent/tools.py`](../app/agent/tools.py)
- **Why it exists:** Language models cannot directly access databases. `ToolNode` acts as the bridge: when the model emits an `AIMessage` containing structured `tool_calls`, `ToolNode` safely executes the corresponding Python functions.
- **Input received:** The latest `AIMessage` containing `tool_calls` (e.g., `[{"name": "get_alerts", "args": {"mission_id": "MISSION-001"}}]`).
- **What it does:**
  1. Inspects each requested tool call.
  2. Calls the matching Python function from [`ALL_TOOLS`](../app/agent/tools.py#L377) (e.g. `get_alerts`, `search_vlm_detections`, `get_object_history`).
  3. Packages the returned dictionary into a `ToolMessage` with a matching `tool_call_id`.
- **Output / State update produced:**
  ```python
  {
      "messages": [ToolMessage(...)]   # Appended to state["messages"]
  }
  ```

---

### Node 3: `collect_tool_evidence`
- **Location:** [`app/agent/graph.py` lines 44–88](../app/agent/graph.py#L44-L88)
- **Why it exists:** When tools return surveillance data, they include an `evidence_provenance` block listing verified database IDs (e.g., `FRAME-001`, `person_01`, `VLM-...`). This node extracts those IDs and registers them into `AgentState["evidence_refs"]`. This registry is later used by the final guard to catch hallucinations.
- **Input received:** `state["messages"]`.
- **What it does:**
  1. Scans backward through `state["messages"]`, inspecting the most recent contiguous block of `ToolMessage` objects.
  2. Parses the JSON tool payload.
  3. Extracts any tool error strings into `errors`.
  4. Extracts all IDs from `evidence_provenance`:
     - `frame_ids` (e.g., `FRAME-001`)
     - `track_ids` (e.g., `person_01`)
     - `alert_ids` (e.g., `MISSION-001|loitering|...`)
     - `analysis_ids` (e.g., `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1`)
     - `detection_ids` (e.g., `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1`)
- **Output / State update produced:**
  ```python
  {
      "evidence_refs": new_evidence,   # Merged via merge_evidence reducer (deduplicated)
      "errors": errors,                # Appended via append_errors reducer
  }
  ```

---

### Node 4: `final_guard_node`
- **Location:** [`app/agent/graph.py` lines 127–191](../app/agent/graph.py#L127-L191)
- **Why it exists:** This is the deterministic safety boundary. Large language models can hallucinate plausible-sounding frame numbers or incident IDs. This node ensures that any identifier the model cites in its answer was **actually retrieved** from SQLite during the investigation.
- **Input received:** `state["messages"]`, `state["evidence_refs"]`, `state["iteration_count"]`.
- **What it does:**
  1. Normalizes the AI message text content using `_extract_text_content()`.
  2. **Max iterations check:** If the model hit the iteration limit (`iteration_count >= 5`) while still trying to call tools, it generates a safe synthesis listing all verified evidence gathered so far.
  3. **Regex extraction:** Scans the AI text for identifiers:
     - `RE_FRAME_ID` matches `\bFRAME-\d{3,}\b`
     - `RE_ALERT_ID` matches `\bMISSION-[^|\s]+(?:\|[^|\s]+)+\b`
     - `RE_VLM_IDENTIFIER` matches `\bVLM-[a-f0-9]{12}[^\s,\]\)\"']*\b`
  4. **Grounding Audit:** Compares cited IDs against `state["evidence_refs"]`:
     - `unverified_frames = cited_frames - known_frames`
     - `unverified_alerts = cited_alerts - known_alerts`
     - `unverified_vlm = cited_vlm - (known_analyses | known_detections)`
  5. **Warning injection:** If any cited ID is unverified, it appends a visible Markdown alert block:
     ```markdown
     > [!WARNING]
     > Deterministic Grounding Audit: The following cited identifier(s) were NOT verified
     > in the tool retrieval registry during this investigation: FRAME-999.
     ```
- **Output / State update produced:**
  ```python
  {
      "messages": [AIMessage(content=guarded_content)],
      "errors": ["Unverified citations detected: ['FRAME-999']"],
  }
  ```

---

## 5. How the Routing Decision Works

The routing logic between nodes is controlled by [`conditional_router`](../app/agent/graph.py#L90):

```python
def conditional_router(state: AgentState) -> Literal["tool_node", "final_guard_node"]:
    messages = state.get("messages", [])
    curr_iter = state.get("iteration_count", 0)

    # Hard safety cutoff: prevent infinite loops
    if curr_iter >= MAX_TOOL_ITERATIONS:
        return "final_guard_node"

    if not messages:
        return "final_guard_node"

    last_msg = messages[-1]
    # Check if the model emitted any tool calls
    if isinstance(last_msg, AIMessage) and getattr(last_msg, "tool_calls", None):
        return "tool_node"

    return "final_guard_node"
```

### The 3 Possible Routing Scenarios

| Scenario | Condition | Router Decision | Destination Node |
|---|---|---|---|
| **Scenario 1: Model Needs Evidence** | `iteration_count < 5` AND `last_msg.tool_calls` is not empty | `"tool_node"` | `tool_node` executes tools, passes results to `collect_tool_evidence`, which loops back to `analyst_node`. |
| **Scenario 2: Model Formulated Final Answer** | `iteration_count < 5` AND `last_msg.tool_calls` is empty (plain text answer) | `"final_guard_node"` | `final_guard_node` audits citations and terminates at `END`. |
| **Scenario 3: Safety Cutoff Hit** | `iteration_count >= 5` ([`MAX_TOOL_ITERATIONS`](../app/agent/state.py#L10)) | `"final_guard_node"` | `final_guard_node` halts further tool execution and provides a safe summary of retrieved evidence. |

---

## 6. How Multi-Turn Persistence (Checkpointing) Works

The Analyst Agent supports stateful conversations across multiple terminal turns using LangGraph's SQLite checkpointer ([`SqliteSaver`](../app/agent/checkpointer.py#L14)).

1. **Storage location:** Stored in `data/agent_checkpoints.sqlite` (separate from the surveillance evidence database `data/drone_security.db`).
2. **Session identification:** Every session has a `thread_id` (e.g. `session-operator-01`). You can pass it via `--thread-id` or let `run_agent.py` generate a random UUID.
3. **How turns accumulate:**
   - On **Turn 1**, the operator asks: *"Were there any alerts in MISSION-001?"*
     The graph retrieves the loitering alert for `person_01` in `FRAME-001` to `FRAME-003`. The state is saved under `thread_id="session-operator-01"`.
   - On **Turn 2**, the operator asks: *"What was that person doing?"*
     Because the same `thread_id` is supplied, LangGraph restores the previous conversation history. The Gemini model sees that "that person" refers to `person_01` and calls `get_object_history(mission_id="MISSION-001", track_id="person_01")` without needing the operator to repeat the IDs!
4. **State isolation:** If Operator B uses `thread_id="session-operator-02"`, their conversation history and evidence registry are completely isolated from Operator A.

---

## 7. Verification and Test Proof

Every aspect of this graph execution flow is verified by automated unit tests in [`tests/test_agent.py`](../tests/test_agent.py):

| Behavior | Test Name in `tests/test_agent.py` | Line Reference |
|---|---|---|
| Tool execution and evidence collection loop | `test_graph_executes_tool_and_collects_evidence` | [`tests/test_agent.py#L215`](../tests/test_agent.py#L215) |
| Deterministic citation guard catches hallucinated IDs | `test_final_guard_flags_hallucinated_citations` | [`tests/test_agent.py#L248`](../tests/test_agent.py#L248) |
| Genuine composite VLM IDs pass without warning | `test_final_guard_passes_genuine_vlm_detection_citations` | [`tests/test_agent.py#L388`](../tests/test_agent.py#L388) |
| Hard iteration limit halts infinite tool loops at 5 | `test_max_tool_iterations_terminates_loop` | [`tests/test_agent.py#L269`](../tests/test_agent.py#L269) |
| Checkpointer preserves history across turns | `test_thread_conversation_persistence_and_isolation` | [`tests/test_agent.py#L302`](../tests/test_agent.py#L302) |
| Deduplicating evidence reducer combines IDs | `test_evidence_reducer_merging_and_deduplication` | [`tests/test_agent.py#L109`](../tests/test_agent.py#L109) |

---

## Related Documentation

- [System Architecture](./SYSTEM_ARCHITECTURE.md) — High-level layout of the three workflows and database schemas.
- [Tools and Data Sources](./TOOLS_AND_DATA_SOURCES.md) — Detailed specifications of all 7 retrieval tools.
- [Developer Glossary](./DEVELOPER_GLOSSARY.md) — Plain-English definitions of LangGraph and surveillance terms.
