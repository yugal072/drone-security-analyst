# Drone Security Analyst Agent — Feature Specification

> **Document Version:** 1.0.0  
> **Status:** Implemented & Verified Prototype  
> **Target Role:** FlytBase Agentic AI Engineer Technical Assignment  

---

## 1. Product Overview

The **Drone Security Analyst Agent** is an intelligent, evidence-grounded surveillance prototype designed for industrial facilities and commercial property owners. Monitoring large physical perimeters (such as gates, equipment yards, and warehouse boundaries) traditionally demands continuous manual review of video feeds or produces alert fatigue from noisy, uncontextualized motion sensors.

This prototype automates property monitoring by ingesting drone video-frame streams and synchronized flight telemetry, analyzing captured images through a Vision-Language Model (VLM), persisting frame-indexed metadata in an indexed relational database, maintaining cross-frame temporal context, evaluating deterministic security rules, and providing an AI security analyst agent that answers operational queries with verified citations and actionable security recommendations.

```mermaid
flowchart LR
    Drone["Drone Telemetry<br/>& Video Frames"] --> Pipeline["Ingestion & Context<br/>Pipeline"]
    Pipeline --> DB[("Indexed SQLite<br/>Evidence Store")]
    DB --> Rules["Deterministic<br/>Security Rules"]
    Rules --> Alerts["Security Alerts"]
    DB --> Agent["LangGraph AI<br/>Analyst Agent"]
    Alerts --> Agent
    Agent --> Operator["Security Operator<br/>(Natural Language Q&A)"]
```

---

## 2. Key Functional Requirements

The prototype fulfills three core requirements:

### Requirement 1: Automated Visual Monitoring and Event Logging

#### Expected Behavior
The system must accept video frames accompanied by synchronized spatial telemetry (latitude, longitude, altitude, zone) and UTC timestamps. It must extract structured object observations (type, color, activity, confidence, track identity), store them idempotently, and analyze still imagery using a Vision-Language Model without hallucinating motion or cross-frame tracking from isolated frames.

#### Relevant Implementation
- **Telemetry & Frame Ingestion:** [`app/ingestion.py`](file:///D:/ml/drone-security-analyst/app/ingestion.py) parses and validates ISO 8601 timestamps with mandatory timezone offsets, pairing telemetry coordinates with frame identifiers (`FRAME-001` through `FRAME-012`).
- **Relational Schema:** [`app/database.py`](file:///D:/ml/drone-security-analyst/app/database.py) defines the `missions`, `frames`, and `observations` tables with strict foreign key enforcement.
- **Multimodal Perception Layer:** [`app/perception/gemini_analyzer.py`](file:///D:/ml/drone-security-analyst/app/perception/gemini_analyzer.py) integrates Google Gemini Vision (default: `gemini-3.5-flash-lite`, configurable via `GEMINI_MODEL`) using Pydantic schemas ([`app/perception/schemas.py`](file:///D:/ml/drone-security-analyst/app/perception/schemas.py)) and conservative prompts (`PROMPT_VERSION = "1.0.1"`) to extract image captions and detection bounding attributes.
- **Content-Addressable Caching:** [`app/perception/ingestion.py`](file:///D:/ml/drone-security-analyst/app/perception/ingestion.py) computes SHA-256 hashes of image bytes to prevent redundant API calls while invalidating cache on prompt version updates.

#### Validation
- `tests/test_pipeline.py`: Validates 12-frame ingestion idempotency and empty frame handling (`FRAME-008`, `FRAME-012`).
- `tests/test_vision.py`: Tests Pydantic schema validation, confidence bounds `[0.0, 1.0]`, and mocked Gemini Vision parsing.
- `tests/test_vlm_ingestion.py`: Verifies SHA-256 content caching, prompt version cache invalidation, path traversal security, and exponential backoff retry.

---

### Requirement 2: Context-Aware Security Alerts and Incident Investigation

#### Expected Behavior
Rather than treating each frame in isolation, the system must reconstruct object timelines across frames. It must group sequential observations of the same entity into continuous episodes, handle inter-frame observation gaps gracefully, and trigger deterministic alerts when predefined security conditions are met. Alert generation must be separated from natural language reasoning.

#### Relevant Implementation
- **Context Management:** [`app/context/manager.py`](file:///D:/ml/drone-security-analyst/app/context/manager.py) and [`app/context/models.py`](file:///D:/ml/drone-security-analyst/app/context/models.py) maintain `TrackContext` and `MissionContext`. Consecutive observations of a track in the same zone with the same activity are merged into an `ObservationEpisode`. A gap $> 45$ seconds or a change in activity/zone breaks the episode.
- **Loitering Detection Rule:** [`app/rules.py`](file:///D:/ml/drone-security-analyst/app/rules.py) evaluates standing episodes of `person` tracks in `main_gate`. If the observed duration between the first and last frame in an unbroken episode reaches $\ge 60.0$ seconds, a `medium` severity alert is generated and stored idempotently in the `alerts` table.
- **Vehicle Ingress Counter:** [`app/rules.py::count_vehicle_entries`](file:///D:/ml/drone-security-analyst/app/rules.py#L121) counts explicit `activity=entering` events for tracked vehicles, distinguishing ingress from internal movements or egress.

#### Validation
- `tests/test_context.py`: Tests chronological observation aggregation, out-of-order rejection, episode duration calculation, and rejection of uncalibrated VLM detections from persistent tracking.
- `tests/test_pipeline.py`: Tests loitering alert triggering for `person_01` (60s standing in `main_gate` across `FRAME-001`–`FRAME-003`), and validates that standing interrupted by walking, zone change, or $>45$s time gap does NOT alert.

---

### Requirement 3: Searchable Frame-Level Evidence and AI-Powered Mission Analysis

#### Expected Behavior
Stored frames, telemetry, observations, alerts, and visual detections must be indexed for sub-millisecond retrieval. A multi-turn AI analyst agent must enable security personnel to investigate missions using natural language, verify cited evidence deterministically, communicate negative findings without hallucination, and recommend operational follow-up actions.

#### Relevant Implementation
- **Composite Indexing:** [`app/database.py`](file:///D:/ml/drone-security-analyst/app/database.py) indexes `frames(mission_id, timestamp)`, `frames(zone, timestamp)`, `observations(object_type, track_id)`, and `observations(frame_id)`.
- **LangGraph State Workflow:** [`app/agent/graph.py`](file:///D:/ml/drone-security-analyst/app/agent/graph.py) connects `analyst_node`, `conditional_router`, `tool_node`, `collect_tool_evidence`, and `final_guard_node`.
- **Read-Only Evidence Tools:** [`app/agent/tools.py`](file:///D:/ml/drone-security-analyst/app/agent/tools.py) provides 7 tools (`get_mission_context`, `get_object_history`, `get_alerts`, `search_ground_truth_observations`, `search_vlm_detections`, `search_frames`, `get_database_summary`) with structured `evidence_provenance` returns.
- **Deterministic Grounding Guard:** [`app/agent/graph.py::final_guard_node`](file:///D:/ml/drone-security-analyst/app/agent/graph.py#L127) audits all cited `FRAME-xxx`, alert IDs, and `VLM-xxx` detection IDs against the retrieved evidence registry, appending a warning if unverified identifiers are detected.
- **Session Persistence:** [`app/agent/checkpointer.py`](file:///D:/ml/drone-security-analyst/app/agent/checkpointer.py) maintains multi-turn conversation memory via SQLite checkpointing.
- **Actionable Recommendations:** [`app/agent/prompts.py`](file:///D:/ml/drone-security-analyst/app/agent/prompts.py#L36) instructs the agent to separate facts from recommendations (e.g. reviewing video frames, cross-referencing badge logs, dispatching human guards).

#### Validation
- `tests/test_agent.py`: 34 tests validating tool contracts, composite VLM detection ID parsing, prompt-version deduplication, grounding audit, and Scenarios 1–5 regression tests.
- `tests/test_benchmark.py`: 22 tests validating synthetic benchmark determinism, isolated DB integrity, query plan index usage, and JSON/CSV results.
- `scripts/benchmark_scalability.py`: Demonstrates sub-millisecond to low-millisecond retrieval across 100, 1,000, and 5,000 frames.

---

## 3. Assumptions and Operating Boundaries

1. **Local Prototype Execution:** The prototype operates as an assignment demonstration on local SQLite stores (`data/drone_security.db` and `data/agent_checkpoints.sqlite`).
2. **Fixed Facility Scoping:** The current simulation models an industrial site with zones `main_gate`, `warehouse`, `parking`, and `perimeter`.
3. **Discrete Temporal Sampling:** Telemetry and frames are sampled at discrete intervals (e.g., every 30 seconds). The system proves presence at sample times; it does not assume continuous physical stillness during unobserved gaps.
4. **Epistemic Layer Separation:** Ground truth carries verified, persistent `track_id` values. Still-frame VLM predictions carry image-scoped detection IDs and are not automatically merged into multi-frame tracks without calibrated camera metadata or visual re-identification embeddings.

---

## 4. Formal Acceptance Criteria & Verification Mapping

The table below defines the formal acceptance criteria for the Drone Security Analyst prototype and maps each to its automated verification test:

| ID | Functional Area | Acceptance Criteria | Automated Test Coverage | Status |
| :--- | :--- | :--- | :--- | :---: |
| **AC-01** | Ingestion & Schema | A valid scenario with $N$ frames produces $N$ stored frames and corresponding observations with ISO 8601 timezone-aware timestamps and telemetry coordinates. | `tests/test_pipeline.py::test_run_pipeline_success` | ✅ PASS |
| **AC-02** | Validation & Fail-Fast | Scenarios omitting required fields or lacking explicit timezone offsets are rejected immediately before database insertion. | `tests/test_pipeline.py::test_validate_scenario_missing_keys` | ✅ PASS |
| **AC-03** | Ingestion Idempotency | Re-executing ingestion with the same scenario inserts 0 duplicate frames, 0 duplicate observations, and 0 duplicate alerts. | `tests/test_pipeline.py::test_pipeline_idempotency` | ✅ PASS |
| **AC-04** | Rule Determinism | An unbroken standing episode $\ge 60$s in `main_gate` triggers exactly one loitering alert. Repeated runs do not duplicate alerts. | `tests/test_pipeline.py::test_loitering_alert_generated` | ✅ PASS |
| **AC-05** | Identity Separation | Two distinct objects with separate `track_id` values maintain separate lifecycles regardless of similar descriptions. | `tests/test_context.py::test_track_isolation` | ✅ PASS |
| **AC-06** | Episode Continuity | Inter-frame temporal gaps $> 45$ seconds or changes in activity/zone break observation continuity into distinct episodes. | `tests/test_context.py::test_episode_gap_break` | ✅ PASS |
| **AC-07** | VLM Structured Output | Gemini Vision outputs strictly conform to `RawFrameAnalysis` Pydantic models with confidence bounded in $[0.0, 1.0]$. | `tests/test_vision.py::test_raw_frame_analysis_schema` | ✅ PASS |
| **AC-08** | Perception Caching | SHA-256 content hashes prevent duplicate billable API calls; upgrading prompt versions invalidates stale cache entries. | `tests/test_vlm_ingestion.py::test_cache_invalidation` | ✅ PASS |
| **AC-09** | Citation Grounding | LangGraph agent answers cite genuine database IDs; unverified or hallucinated IDs are flagged by `final_guard_node`. | `tests/test_agent.py::test_final_guard_node` | ✅ PASS |
| **AC-10** | Scalability & Isolation | SQLite compound indexes maintain sub-millisecond retrieval across up to 5,000 frames without altering production data. | `tests/test_benchmark.py::test_benchmark_execution` | ✅ PASS |


