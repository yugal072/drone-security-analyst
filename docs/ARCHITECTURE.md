# Drone Security Analyst Agent — Architecture Specification

> **Document Version:** 1.0.0  
> **Status:** Implemented & Verified Prototype  
> **Target Role:** FlytBase Agentic AI Engineer Technical Assignment  

---

## 1. System Overview

The **Drone Security Analyst Agent** is structured around a modular, decoupled architecture that processes drone surveillance telemetry and video frames, evaluates deterministic security rules, manages object lifecycles across temporal windows, and provides an evidence-grounded AI analyst agent powered by LangGraph and Google Gemini.

### 1.1 Architecture Diagram: Overall System

```mermaid
flowchart TD
    subgraph Ingestion ["1. Ingestion Layer"]
        Sim["Simulated Mission Scenario<br/>(demo_mission.json)"]
        RawFrames["Raw Surveillance Images<br/>(data/frames/*.png)"]
        Manifest["Image Manifest<br/>(manifest.json)"]
    end

    subgraph Perception ["2. Multimodal Perception Layer"]
        Analyzer["GeminiVisionAnalyzer<br/>(google-genai SDK)"]
        Schemas["Pydantic Schemas<br/>(FrameAnalysis, Detection)"]
        PromptV["Prompt Versioning<br/>(PROMPT_VERSION = 1.0.1)"]
        Cache["SHA-256 Content Hash Cache"]
    end

    subgraph Persistence ["3. Relational Storage Layer (SQLite)"]
        DB[("data/drone_security.db")]
        MissionsTable["missions"]
        FramesTable["frames (indexed)"]
        ObsTable["observations (indexed)"]
        AlertsTable["alerts (indexed)"]
        VLMAnalyses["vlm_frame_analyses (indexed)"]
        VLMDetections["vlm_detections (indexed)"]
    end

    subgraph ContextAlerts ["4. Context Management & Security Rules"]
        CtxMgr["ContextManager<br/>(Chronological In-Memory Aggregator)"]
        Episodes["Episode Segmenter<br/>(45s Gap Boundary)"]
        LoiteringRule["detect_loitering()<br/>(>=60s standing in main_gate)"]
        EntryCounter["count_vehicle_entries()<br/>(activity=entering)"]
    end

    subgraph AgentLayer ["5. LangGraph Analyst Agent"]
        AgentGraph["StateGraph Workflow"]
        ModelFactory["get_agent_model()<br/>(gemini-3.5-flash-lite)"]
        Tools["7 Read-Only Database Tools<br/>(app/agent/tools.py)"]
        Checkpointer[("SqliteSaver Checkpoints<br/>(agent_checkpoints.sqlite)")]
        CitationGuard["final_guard_node<br/>(Deterministic Grounding Audit)"]
    end

    subgraph Output ["6. Operator Interaction"]
        CLI["CLI Interface<br/>(scripts/run_agent.py)"]
        Recommendations["Evidence-Based Recommendations<br/>(Footage Review, Badge Logs, Guard Dispatch)"]
    end

    %% Connections
    Sim -->|Validate & Ingest| FramesTable
    Sim -->|Validate & Ingest| ObsTable
    Sim -->|Register| MissionsTable

    RawFrames --> Analyzer
    Manifest --> Analyzer
    Analyzer --> Schemas
    Analyzer --> PromptV
    Analyzer --> Cache
    Analyzer -->|Persist Analysis| VLMAnalyses
    Analyzer -->|Persist Detections| VLMDetections

    FramesTable --> CtxMgr
    ObsTable --> CtxMgr
    CtxMgr --> Episodes
    Episodes --> LoiteringRule
    ObsTable --> EntryCounter
    LoiteringRule -->|Store Alert| AlertsTable

    MissionsTable -.-> DB
    FramesTable -.-> DB
    ObsTable -.-> DB
    AlertsTable -.-> DB
    VLMAnalyses -.-> DB
    VLMDetections -.-> DB

    DB --> Tools
    Tools --> AgentGraph
    ModelFactory --> AgentGraph
    Checkpointer <--> AgentGraph
    AgentGraph --> CitationGuard
    CitationGuard --> CLI
    CLI --> Recommendations
```

### 1.2 Component Responsibility & Boundary Matrix

| Component | Responsibility and System Boundary | Source Anchors |
| :--- | :--- | :--- |
| **Mission Ingestion** | Reads and validates raw scenario JSON; checks all frames, tracks, and timestamps before writing. Telemetry and object IDs are supplied ground-truth, not inferred. | [`app/ingestion.py`](file:///D:/ml/drone-security-analyst/app/ingestion.py), [`app/repository.py`](file:///D:/ml/drone-security-analyst/app/repository.py) |
| **Rule Engine** | Deterministic security rule evaluation (`detect_loitering`, `count_vehicle_entries`) operating directly on SQLite evidence rows without external model calls. | [`app/rules.py`](file:///D:/ml/drone-security-analyst/app/rules.py) |
| **Context Manager** | Rebuilds object timelines and observation episodes. Merges consecutive observations ($<45$s gap) and strictly rejects uncalibrated VLM detections from persistent tracking. | [`app/context/manager.py`](file:///D:/ml/drone-security-analyst/app/context/manager.py) |
| **Evidence Database** | SQLite schema holding `missions`, `frames`, `observations`, `alerts`, `vlm_frame_analyses`, and `vlm_detections` with foreign-key constraints and compound B-tree indexes. | [`app/database.py`](file:///D:/ml/drone-security-analyst/app/database.py), [`app/repository.py`](file:///D:/ml/drone-security-analyst/app/repository.py) |
| **Vision Perception Analyzer** | Analyzes still drone captures using Google Gemini Vision, structured Pydantic schemas, conservative prompts, and SHA-256 caching. IDs are image-scoped (`det_1`, `det_2`). | [`app/perception/gemini_analyzer.py`](file:///D:/ml/drone-security-analyst/app/perception/gemini_analyzer.py), [`app/perception/schemas.py`](file:///D:/ml/drone-security-analyst/app/perception/schemas.py) |
| **Analyst Agent & Tools** | Stateful LangGraph workflow with 7 read-only retrieval tools, `SqliteSaver` conversation checkpointer, and deterministic citation grounding guard. | [`app/agent/graph.py`](file:///D:/ml/drone-security-analyst/app/agent/graph.py), [`app/agent/tools.py`](file:///D:/ml/drone-security-analyst/app/agent/tools.py), [`app/agent/prompts.py`](file:///D:/ml/drone-security-analyst/app/agent/prompts.py) |
| **CLI & Operations** | Command-line interfaces for pipeline ingestion (`app/main.py`), image perception (`scripts/analyze_images.py`), agent queries (`scripts/run_agent.py`), and benchmarks. | [`app/main.py`](file:///D:/ml/drone-security-analyst/app/main.py), [`scripts/run_agent.py`](file:///D:/ml/drone-security-analyst/scripts/run_agent.py) |

---

## 2. Core Architectural Subsystems

### A. Data Ingestion Pipeline

The ingestion pipeline handles raw drone surveillance mission data:

1. **Mission Scenario Ingestion:**
   - Evaluated by [`app/ingestion.py`](file:///D:/ml/drone-security-analyst/app/ingestion.py) via `ingest_mission()`.
   - Accepts scenario payloads such as [`data/scenarios/demo_mission.json`](file:///D:/ml/drone-security-analyst/data/scenarios/demo_mission.json).
   - Validates that each mission defines a unique `mission_id`, `drone_id`, `mission_date`, `timezone`, and `source`.
   - Ingestion is strictly **idempotent**: running the pipeline multiple times does not create duplicate mission records.

2. **Simulated Telemetry Pairing:**
   - Every video frame record contains explicit spatial telemetry: `latitude` (float), `longitude` (float), `altitude_m` (float), `zone` (e.g. `main_gate`, `warehouse`), and an ISO 8601 timestamp with an explicit timezone offset (e.g. `2026-11-06T00:00:00+05:30`).
   - If a timestamp lacks timezone information, ingestion raises a `ValueError` immediately to prevent ambiguous temporal indexing.

3. **Frame & Observation Extraction:**
   - A frame record can contain zero, one, or multiple object observations.
   - Observations capture `object_type` (`person`, `vehicle`), `track_id` (`person_01`, `vehicle_01`), `activity` (`standing`, `walking`, `entering`, `inside`, `exiting`), `color`, and `confidence` $\in [0.0, 1.0]$.
   - Empty frames (e.g. `FRAME-008` and `FRAME-012` where no objects are present) are stored with an empty observations array to accurately record surveillance coverage during quiescent periods.

---

### B. Perception Pipeline (Vision-Language Model)

The perception subsystem analyzes physical drone frame captures without confusing still-image predictions with persistent multi-frame tracking:

1. **Multimodal Analyzer:**
   - Located in [`app/perception/gemini_analyzer.py`](file:///D:/ml/drone-security-analyst/app/perception/gemini_analyzer.py) (`GeminiVisionAnalyzer`).
   - Built on the modern Google GenAI SDK (`google-genai`).
   - Analyzes local `.png` and `.jpg` captures using structured output prompting.
   - Default model: `gemini-3.5-flash-lite` (configurable via `GEMINI_MODEL`).

2. **Schema Enforcement & Classification:**
   - Pydantic models in [`app/perception/schemas.py`](file:///D:/ml/drone-security-analyst/app/perception/schemas.py):
     - `FrameAnalysis`: `caption`, `detections`, `model_name`, `prompt_version`, `latency_ms`.
     - `Detection`: `detection_id`, `object_type` (`person`, `vehicle`, `unknown`), `color`, `activity`, `confidence` $\in [0.0, 1.0]$, `visual_evidence`.
   - **Conservative Activity Prompts (`PROMPT_VERSION = "1.0.1"`):** Enforces strict still-frame semantics in [`app/perception/prompts.py`](file:///D:/ml/drone-security-analyst/app/perception/prompts.py). If a single still image shows a vehicle near an open gate without explicit proof of boundary crossing, it must classify the activity as `unknown` or `parked`—never hallucinating speed, continuous trajectory, or intent.

3. **Content-Addressable Caching:**
   - In [`app/perception/ingestion.py`](file:///D:/ml/drone-security-analyst/app/perception/ingestion.py), every image is hashed via SHA-256 before inference.
   - The primary cache lookup checks `vlm_frame_analyses` for `(image_hash, model_name, prompt_version)`.
   - If a prompt version changes (e.g. upgrading from `1.0.0` to `1.0.1`), cache lookup misses automatically, triggering re-analysis while preserving historical records for comparison.

---

### C. Persistence and Indexing

Storage is managed by SQLite in [`app/database.py`](file:///D:/ml/drone-security-analyst/app/database.py) with foreign keys strictly enabled (`PRAGMA foreign_keys = ON`).

#### Schema Relationship Diagram

```mermaid
erDiagram
    missions ||--o{ frames : "contains"
    frames ||--o{ observations : "contains"
    missions ||--o{ alerts : "triggers"
    vlm_frame_analyses ||--o{ vlm_detections : "extracts"

    missions {
        string mission_id PK
        string drone_id
        string mission_date
        string timezone
        string source
        string created_at
    }

    frames {
        string frame_id PK
        string mission_id FK
        string drone_id
        string timestamp
        real latitude
        real longitude
        real altitude_m
        string zone
        string description
        string image_path
    }

    observations {
        string observation_id PK
        string frame_id FK
        string object_type
        string track_id
        string color
        string activity
        real confidence
    }

    alerts {
        string alert_id PK
        string mission_id FK
        string event_type
        string severity
        string track_id
        string zone
        string start_time
        string end_time
        real duration_seconds
        string evidence_frame_ids
        string status
    }

    vlm_frame_analyses {
        string analysis_id PK
        string image_name
        string image_hash
        string model_name
        string prompt_version
        real latency_ms
        string status
    }

    vlm_detections {
        string detection_id PK
        string analysis_id FK
        string object_type
        string color
        string activity
        real confidence
        string visual_evidence
    }
```

#### Indexing Strategy
To ensure sub-millisecond retrieval as frame counts scale, composite B-tree indexes are maintained:
1. `idx_frames_mission_timestamp` ON `frames(mission_id, timestamp)`: Supports temporal range scans within a mission.
2. `idx_frames_zone_timestamp` ON `frames(zone, timestamp)`: Powers zone-specific time-bounded queries.
3. `idx_observations_object_track` ON `observations(object_type, track_id)`: Accelerates object-level lifecycle queries.
4. `idx_observations_frame` ON `observations(frame_id)`: Optimizes joins between frames and observations.
5. `idx_alerts_mission_event` ON `alerts(mission_id, event_type)`: Accelerates alert filtering.
6. `idx_vlm_analyses_hash` ON `vlm_frame_analyses(image_hash, model_name)`: Powers perception cache checks.

> For empirical benchmark measurements across 100, 1,000, and 5,000 frames demonstrating index plan usage and linear scalability, see [`docs/SCALABILITY_BENCHMARK.md`](./SCALABILITY_BENCHMARK.md).

---

### D. Context Management

Located in [`app/context/manager.py`](file:///D:/ml/drone-security-analyst/app/context/manager.py) and [`app/context/models.py`](file:///D:/ml/drone-security-analyst/app/context/models.py), the `ContextManager` maintains chronological continuity across discrete frames:

1. **In-Memory Reconstruction:**
   - Reconstructs full mission and track contexts from stored SQLite observations via `load_from_database(mission_id)`.
   - Separates tracks across distinct missions even if track identifiers collide.

2. **Temporal Continuity & Episode Segmentation:**
   - Raw observations are sorted chronologically by timestamp.
   - Grouped into `ObservationEpisode` records based on continuous activity and location.
   - **45-Second Boundary:** If the time gap between consecutive observations of a track exceeds 45 seconds (`MAX_EPISODE_GAP_SECONDS = 45.0`), or if the entity changes its zone or activity, the current episode concludes and a new episode begins.
   - Calculates exact observed duration: $\Delta t = t_{\text{last}} - t_{\text{first}}$.

3. **Safeguard Against Uncalibrated VLM Pollution:**
   - `ContextManager.add_observation()` explicitly rejects uncalibrated VLM detections (`is_vlm_detection` or `detection_id`).
   - Prevents single still-frame visual detections from masquerading as persistent multi-frame tracks without validated re-identification tracking.

---

### E. Alert Pipeline

Alert generation is deterministic and decoupled from LLM inference:

1. **Loitering Detection Rule (`detect_loitering` in `app/rules.py`):**
   - Scans stored observations for `object_type == "person"`, `activity == "standing"`, and `zone == "main_gate"`.
   - Iterates over continuous episodes obeying the 45-second continuity boundary.
   - If an unbroken episode has $\Delta t \ge 60.0\text{ seconds}$, an alert record is synthesized:
     - `alert_id`: Composite deterministic string `"{mission_id}|{event_type}|{track_id}|{zone}|{start_time}"`.
     - `severity`: `"medium"`.
     - `evidence_frame_ids`: Array of all frame IDs within the qualifying episode (e.g. `["FRAME-001", "FRAME-002", "FRAME-003"]`).
     - Inserted idempotently via `insert_alert()`.

2. **Vehicle Entry Counter (`count_vehicle_entries` in `app/rules.py`):**
   - Filters a tracked vehicle's lifecycle history strictly for `activity == "entering"`.
   - Observations where the vehicle is `inside` or `exiting` do not increment the entry counter.

---

### F. LangGraph Analyst Agent

The AI Analyst Agent enables security operators to investigate missions using natural language while guaranteeing that all factual assertions are backed by database evidence:

#### Architecture Diagram: Agent Investigation Workflow

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Security Operator
    participant CLI as scripts/run_agent.py
    participant Checkpoint as agent_checkpoints.sqlite
    participant Graph as LangGraph StateGraph
    participant Model as Gemini (gemini-3.5-flash-lite)
    participant Router as conditional_router
    participant ToolNode as LangGraph ToolNode
    participant Tools as 7 DB Tools (app/agent/tools.py)
    participant DB as drone_security.db
    participant Reducer as collect_tool_evidence
    participant Guard as final_guard_node

    Operator->>CLI: "What security alerts occurred?"
    CLI->>Checkpoint: Load thread history (thread_id)
    Checkpoint-->>CLI: Existing Message State
    CLI->>Graph: invoke({"messages": [HumanMessage], "mission_id": "MISSION-001"})
    
    Graph->>Model: invoke(SystemPrompt + Messages + ToolDefs)
    Model-->>Graph: AIMessage(tool_calls=[get_alerts(mission_id="MISSION-001")])
    
    Graph->>Router: Inspect last message
    Router->>ToolNode: Route to "tool_node" (tool call present)
    
    ToolNode->>Tools: get_alerts("MISSION-001")
    Tools->>DB: SELECT * FROM alerts WHERE mission_id = ?
    DB-->>Tools: Alert rows
    Tools-->>ToolNode: Tool JSON result + evidence_provenance
    ToolNode-->>Graph: ToolMessage(content=JSON)
    
    Graph->>Reducer: collect_tool_evidence(state)
    Reducer-->>Graph: Update state.evidence_refs (frame_ids, alert_ids, track_ids)
    
    Graph->>Model: invoke(Messages + ToolMessage)
    Model-->>Graph: AIMessage("A loitering alert occurred at main_gate [FRAME-001]...")
    
    Graph->>Router: Inspect last message
    Router->>Guard: Route to "final_guard_node" (no tool calls)
    
    Guard->>Guard: Regex audit: cited IDs vs state.evidence_refs
    alt Citations Verified
        Guard-->>Graph: Return final answer unmodified
    else Citations Unverified
        Guard-->>Graph: Append Warning: Deterministic Grounding Audit
    end

    Graph->>Checkpoint: Save final state checkpoint
    Graph-->>CLI: Final AIMessage
    CLI-->>Operator: Display grounded response + recommendations
```

#### Detailed Agent Components:
1. **Agent State (`app/agent/state.py`):**
   - `messages`: Conversation history accumulated via `add_messages`.
   - `evidence_refs`: Evidence provenance registry merging `frame_ids`, `track_ids`, `alert_ids`, `analysis_ids`, and `detection_ids` without duplicates.
   - `iteration_count`: Number of tool round-trips (capped at `MAX_TOOL_ITERATIONS = 5` to prevent infinite loops).
   - `errors`: Accumulated operational warnings.

2. **Seven Read-Only Database Tools (`app/agent/tools.py`):**
   - `get_mission_context(mission_id)`: Returns high-level mission timeline, track counts, and alert types.
   - `get_object_history(mission_id, track_id)`: Returns lifecycle history and observation episodes for an entity.
   - `get_alerts(mission_id, severity, event_type)`: Returns registered security alerts and evidence frames.
   - `search_ground_truth_observations(...)`: Filters ground-truth observations by object type, activity, zone, time.
   - `search_vlm_detections(...)`: Searches visual detections with always-on prompt version deduplication.
   - `search_frames(...)`: Searches individual frame metadata and scene descriptions.
   - `get_database_summary()`: Returns system-wide statistics for ground-truth and perception layers.

3. **Deterministic Grounding Guard (`final_guard_node` in `app/agent/graph.py`):**
   - Evaluates the model's response using strict regular expressions:
     - `RE_FRAME_ID`: Matches `FRAME-xxx`
     - `RE_ALERT_ID`: Matches `MISSION-xxx|...`
     - `RE_VLM_IDENTIFIER`: Matches `VLM-xxx` (both analysis IDs and composite detection IDs like `VLM-...:det_1`)
   - Audits all cited identifiers against the `evidence_refs` set gathered during tool execution.
   - If unverified citations appear, appends a `[!WARNING] Deterministic Grounding Audit` notice.

4. **Actionable Security Recommendations (`app/agent/prompts.py`):**
   - Guides the agent to separate factual evidence from suggested operational follow-up actions.
   - Standard recommendations include:
     - Loitering: Review video frames, cross-reference badge logs, notify physical security.
     - Repeated vehicle entry: Verify delivery/contractor schedules, check gate access logs, human guard inspection.
     - Negative evidence: State that no database records were found without claiming definitive proof of physical non-existence.

---

## 3. Frame Indexing & Retrieval Architecture

### Diagram 3: Frame Indexing and Retrieval Flow

```mermaid
flowchart LR
    subgraph WritePath ["Write Path (Ingestion & Storage)"]
        FrameIn["Frame Record<br/>{frame_id, timestamp, zone, ...}"] --> InsertFrame["insert_frame()"]
        ObsIn["Observation Records<br/>{track_id, object_type, ...}"] --> InsertObs["insert_observation()"]
        InsertFrame --> FramesTable[("Table: frames")]
        InsertObs --> ObsTable[("Table: observations")]
        
        FramesTable --> Idx1["Index: idx_frames_mission_timestamp<br/>(mission_id, timestamp)"]
        FramesTable --> Idx2["Index: idx_frames_zone_timestamp<br/>(zone, timestamp)"]
        ObsTable --> Idx3["Index: idx_observations_object_track<br/>(object_type, track_id)"]
        ObsTable --> Idx4["Index: idx_observations_frame<br/>(frame_id)"]
    end

    subgraph QueryPath ["Query Path (Read-Only Tool Retrieval)"]
        Q1["Q1: Mission & Time Range<br/>WHERE mission_id=? AND timestamp BETWEEN ? AND ?"]
        Q2["Q2: Zone & Time Range<br/>WHERE zone=? AND timestamp BETWEEN ? AND ?"]
        Q3["Q3: Object Type Query<br/>WHERE object_type=? JOIN frames"]

        Q1 -->|B-Tree Index Scan| Idx1
        Q2 -->|B-Tree Index Scan| Idx2
        Q3 -->|B-Tree Index Scan| Idx3
        Idx3 -->|Join Lookup| Idx4

        Idx1 --> Result["Sub-Millisecond<br/>Result Set"]
        Idx2 --> Result
        Idx4 --> Result
        Result --> ToolProv["Tool Payload +<br/>evidence_provenance"]
    end
```

### Retrieval Latency Characteristics
As verified in the scalability benchmark:
- **100 Frames (198 Obs):** Query latency is $\approx 0.04 - 0.08\text{ ms}$.
- **1,000 Frames (2,025 Obs):** Query latency is $\approx 0.35 - 0.51\text{ ms}$.
- **5,000 Frames (9,965 Obs):** Query latency remains $< 3.5\text{ ms}$.
Because queries execute via composite B-tree index seeks rather than table scans, latency scales with the number of qualifying rows rather than total database size.
