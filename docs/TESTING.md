# Drone Security Analyst Agent — Testing and Validation Specification

> **Document Version:** 1.0.0  
> **Status:** 104 Tests Passing (100% Offline Automated Suite)  
> **Target Role:** FlytBase Agentic AI Engineer Technical Assignment  

---

## 1. Testing Strategy Overview

The testing architecture for the **Drone Security Analyst Agent** is designed to guarantee high reproducibility, strict evidence verification, and complete offline execution with zero API costs.

```mermaid
flowchart TD
    subgraph Suite ["Automated Test Suite (104 Tests, 0 Failures)"]
        Unit["Unit Tests (Schemas, Reducers, Rules)"]
        Integration["Integration Tests (Pipelines, Caching, Context)"]
        AgentTests["Agent & Tool Contract Tests (StateGraph, Provenance, Guard)"]
        BenchTests["Benchmark & Indexing Tests (Correctness, Isolation, Plans)"]
    end

    subgraph Strategies ["Isolation & Mocking Strategies"]
        TempDB["Temporary SQLite Databases (tempfile.TemporaryDirectory)"]
        MockLLM["Mocked Gemini Chat Model (MagicMock / Fake Tool Calls)"]
        MockVision["Mocked Gemini Vision Client (Synthetic JSON Payloads)"]
        WinLock["Windows SQLite Lock Teardown (Active Connection Cleanup)"]
    end

    Unit --> Strategies
    Integration --> Strategies
    AgentTests --> Strategies
    BenchTests --> Strategies
```

---

## 2. Testing Methodology by Layer

### 2.1 Unit Testing Strategy
- **Pydantic Schemas:** [`tests/test_vision.py`](file:///D:/ml/drone-security-analyst/tests/test_vision.py) validates that `RawFrameAnalysis`, `Detection`, and confidence bounds enforce constraints (e.g. confidence $\notin [0, 1]$ raises `ValidationError`).
- **State Reducers:** [`tests/test_agent.py`](file:///D:/ml/drone-security-analyst/tests/test_agent.py) validates that `merge_evidence` deduplicates frame IDs and alert IDs while accumulating sets, and `append_errors` appends unique error strings.
- **Rules Logic:** [`tests/test_pipeline.py`](file:///D:/ml/drone-security-analyst/tests/test_pipeline.py) validates that loitering rules evaluate discrete observations without executing external network or model calls.

### 2.2 Integration Testing Strategy
- **Simulated Ingestion Pipeline:** [`tests/test_pipeline.py`](file:///D:/ml/drone-security-analyst/tests/test_pipeline.py) tests ingestion of [`data/scenarios/demo_mission.json`](file:///D:/ml/drone-security-analyst/data/scenarios/demo_mission.json), asserting that 12 frames, 10 observations, 2 empty frames, and 1 loitering alert are ingested idempotently.
- **Context Accumulation:** [`tests/test_context.py`](file:///D:/ml/drone-security-analyst/tests/test_context.py) tests in-memory and database-reconstructed temporal context across multiple observation episodes.
- **Perception Ingestion & Caching:** [`tests/test_vlm_ingestion.py`](file:///D:/ml/drone-security-analyst/tests/test_vlm_ingestion.py) tests SHA-256 image content hashing, ensuring cached images skip API calls on subsequent runs, and prompt version changes (`1.0.0` vs `1.0.1`) invalidate cache cleanly.

### 2.3 Agent & Tool Testing Strategy
- **Read-Only Tool Contracts:** All 7 tools in [`app/agent/tools.py`](file:///D:/ml/drone-security-analyst/app/agent/tools.py) are tested for parameter validation, non-empty string enforcement, limit caps, and structured `evidence_provenance` blocks.
- **StateGraph Assembly & Guard Node:** Verified by feeding deterministic mock sequences (`AIMessage(tool_calls=[...])` $\rightarrow$ `ToolMessage` $\rightarrow$ `AIMessage`). Tests verify:
  1. `collect_tool_evidence` accumulates evidence into state.
  2. `final_guard_node` passes genuine composite VLM detection citations (`VLM-...:det_1`).
  3. `final_guard_node` catches and flags fabricated citations (`FRAME-999`, unverified detection IDs).
  4. Multi-turn thread isolation persists state across turns on the same thread without leaking into separate threads.
  5. Hard loop limit (`MAX_TOOL_ITERATIONS = 5`) halts infinite tool-calling loops.
  6. Actionable recommendations derive from incident evidence without fabrication.

### 2.4 Scalability Benchmark Testing Strategy
- Implemented in [`tests/test_benchmark.py`](file:///D:/ml/drone-security-analyst/tests/test_benchmark.py) (22 tests).
- Verifies deterministic generation (seed 42), ID uniqueness, foreign key validity, benchmark database isolation (`data/benchmark/scalability_benchmark.db`), query plan index verification, and machine-readable JSON/CSV result generation.

---

## 3. Test Inventory & Execution Summary

All 104 tests execute with:
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Module Breakdown:

| Module | Test Count | Scope | Isolation Strategy | Result |
|---|:---:|---|---|:---:|
| `tests/test_agent.py` | 34 | StateGraph, 7 tools, composite IDs, deduplication, recommendations, Scenarios 1–5 | Mocked Gemini chat model, temporary SQLite DBs | ✅ PASS |
| `tests/test_benchmark.py` | 22 | Benchmark generation, index usage, 9 correctness checks, isolation, CSV/JSON | Dedicated benchmark SQLite DB | ✅ PASS |
| `tests/test_vlm_ingestion.py` | 16 | Image hashing, caching, prompt version invalidation, traversal safety | Mocked Gemini Vision analyzer | ✅ PASS |
| `tests/test_context.py` | 13 | Multi-frame track lifecycle, episode continuity, 45s boundary, VLM pollution block | Temporary SQLite DB | ✅ PASS |
| `tests/test_repository.py` | 8 | Direct SQL queries, foreign-key constraints, duplicate handling, search filters | Temporary SQLite DB | ✅ PASS |
| `tests/test_pipeline.py` | 7 | Scenario idempotency, loitering detection, broken episodes, vehicle entry counting | Temporary SQLite DB | ✅ PASS |
| `tests/test_vision.py` | 4 | Pydantic schema validation, confidence bounds, mocked vision output | In-memory Pydantic validation | ✅ PASS |
| **Total** | **104** | **Complete System Coverage** | **100% Offline Execution** | **✅ PASS** |

---

## 4. Master Test Case Table

The table below records representative automated test cases and end-to-end scenario validations.

| Test ID | Module / Scenario | Input / Action | Expected Result | Actual Result | Mode | Status |
|---|---|---|---|---|:---:|:---:|
| **TC-AGT-01** | `test_agent.py` (Issue 1) | `search_vlm_detections.invoke({})` with 2 analyses (v1.0.0=5, v1.0.1=8) | Returns exactly 8 deduplicated detections from v1.0.1 | 8 detections returned; prompt_version="1.0.1" | Mocked | ✅ PASS |
| **TC-AGT-02** | `test_agent.py` (Issue 1) | `search_vlm_detections.invoke({"prompt_version": "1.0.0"})` | Returns 5 historical detections from v1.0.0 | 5 detections returned; prompt_version="1.0.0" | Mocked | ✅ PASS |
| **TC-AGT-03** | `test_agent.py` (Issue 2) | Model cites genuine composite ID `VLM-aabbccddeeff-...:det_1` returned by tool | `final_guard_node` passes without appending Grounding Audit warning | Zero grounding warnings appended | Mocked | ✅ PASS |
| **TC-AGT-04** | `test_agent.py` (Issue 2) | Model cites fabricated composite ID `VLM-000000000000-...:det_99` | `final_guard_node` flags unverified citation in warning block | Warning appended with unverified ID | Mocked | ✅ PASS |
| **TC-AGT-05** | `test_agent.py` (Issue 4) | `get_agent_model()` called without temperature | kwargs does not include `temperature` (prevents fixed-sampling warning) | Key 'temperature' absent in constructor kwargs | Mocked | ✅ PASS |
| **TC-AGT-06** | `test_agent.py` (Loop cutoff) | Model requests 5 consecutive tool calls | Workflow halts at `iteration_count=5` with safety message | Terminated at 5 rounds; safety synthesis returned | Mocked | ✅ PASS |
| **TC-AGT-07** | `test_agent.py` (Persistence) | Multi-turn conversation across Thread A and Thread B | Thread A preserves Turns 1 & 2; Thread B preserves Turn 1 without crossover | Histories isolated; message counts verified | Mocked | ✅ PASS |
| **TC-AGT-08** | `test_agent.py` (Recommendations) | Loitering alert retrieved for `person_01` in `main_gate` | Output recommends video review, badge log check, property guard notification | Recommended actions returned with valid citations | Mocked | ✅ PASS |
| **TC-AGT-09** | `test_agent.py` (Scenario 1) | Identify vehicle near main gate in `MISSION-001` | Retrieves `vehicle_01` in `FRAME-005` at `12:00:00` in `main_gate` | Correct attributes and citations returned | Mocked | ✅ PASS |
| **TC-AGT-10** | `test_agent.py` (Scenario 2) | Explain repeated appearances of `vehicle_01` | Reports 4 appearances (`FRAME-005`, `006`, `007`, `009`) without claiming continuous tracking | Factual sequence and review recommendation returned | Mocked | ✅ PASS |
| **TC-AGT-11** | `test_agent.py` (Scenario 3) | Query security incidents at midnight in `MISSION-001` | Retrieves loitering alert, duration 60s, frames `FRAME-001`–`FRAME-003` | Exact alert ID and supporting frames cited | Mocked | ✅ PASS |
| **TC-AGT-12** | `test_agent.py` (Scenario 4) | 3-turn follow-up reasoning on single thread | Turn 2 resolves "that vehicle"; Turn 3 resolves `person_01` location | Context maintained; all human turns preserved | Mocked | ✅ PASS |
| **TC-AGT-13** | `test_agent.py` (Scenario 5) | Query unobserved vehicle (motorcycle) near garage | Tool returns 0 records; agent states no records found | No hallucinations; 0 matching records reported | Mocked | ✅ PASS |
| **TC-CTX-01** | `test_context.py` | Add 4 observations for `person_01` (3 standing, 1 walking) | Produces 2 episodes: standing (60s), walking (0s) | Exact durations and frame lists matched | Local DB | ✅ PASS |
| **TC-CTX-02** | `test_context.py` | Add observation with `is_vlm_detection=True` | `ContextManager.add_observation()` raises `ValueError` | Rejection exception raised | Local DB | ✅ PASS |
| **TC-PIP-01** | `test_pipeline.py` | Run `demo_mission.json` twice into clean SQLite DB | 12 frames, 10 observations, 1 alert, 2 empty frames; 2nd run is no-op | Exact counts on 1st & 2nd run (idempotent) | Local DB | ✅ PASS |
| **TC-PIP-02** | `test_pipeline.py` | Standing observations interrupted by walking or zone change | `detect_loitering()` returns empty list (0 alerts) | 0 alerts generated | Local DB | ✅ PASS |
| **TC-PIP-03** | `test_pipeline.py` | Standing observations with 60s gap ($>45$s limit) | `detect_loitering()` returns empty list (0 alerts) | 0 alerts generated | Local DB | ✅ PASS |
| **TC-VLM-01** | `test_vlm_ingestion.py` | Ingest image twice with same prompt version | Second run skips inference via SHA-256 cache | `SKIPPED_CACHE` flag confirmed | Mocked | ✅ PASS |
| **TC-VLM-02** | `test_vlm_ingestion.py` | Ingest image with upgraded prompt version (`1.0.1`) | Cache missed; newly analyzed with prompt version `1.0.1` | New analysis recorded under v1.0.1 | Mocked | ✅ PASS |
| **TC-BNCH-01**| `test_benchmark.py` | Run benchmark across 100, 1,000, 5,000 frames | Insertion rates measured; 9 correctness checks pass | All 9 checks pass; CSV/JSON persisted | Isolated DB | ✅ PASS |
| **TC-BNCH-02**| `test_benchmark.py` | Inspect `EXPLAIN QUERY PLAN` for retrieval queries | Q1 uses `idx_frames_mission_timestamp`, Q2 uses `idx_frames_zone_timestamp` | Indexes confirmed in query plan output | Isolated DB | ✅ PASS |
| **TC-BNCH-03**| `test_benchmark.py` | Compare production DB record counts pre- and post-run | Production database counts completely unchanged | `missions:1, frames:12, obs:10, alerts:1` unchanged | Isolated DB | ✅ PASS |

---

## 5. Live Scenario Validation (Online Model Verification)

In addition to the offline automated suite, live operational scenarios were executed via [`scripts/run_agent.py`](file:///D:/ml/drone-security-analyst/scripts/run_agent.py) against Google Gemini (`gemini-3.5-flash-lite`):

```powershell
# One-shot query
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --question "What security alerts occurred during this mission?"

# Multi-turn conversation
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --thread-id live-operator-session --interactive
```

### Live Validation Results:
1. **Zero Hallucinated Citations:** The deterministic citation guard passed with zero warnings when the live model answered questions regarding `MISSION-001`.
2. **Actionable Recommendations:** The model correctly structured its response with observed facts and actionable security recommendations (e.g., checking visitor badge logs, inspecting gate manifests, dispatching guards).
3. **Epistemic Distinction:** When asked about still images in `data/frames/`, the model explicitly noted that downloaded captures have `NULL` mission metadata and cannot establish continuous multi-frame speed or intent.

---

## 6. Targeted Regression Suites

### 6.1 The 9 Production Bug Regression Tests (Issues 1–4)
Maintained in [`tests/test_agent.py`](file:///D:/ml/drone-security-analyst/tests/test_agent.py):
- **Issue 1 (VLM Deduplication):** `test_search_vlm_detections_no_latest_only_parameter`, `test_search_vlm_detections_default_returns_latest_only`, `test_search_vlm_detections_with_explicit_prompt_version_returns_historical` (guarantees default call returns 8 deduplicated detections from v1.0.1 instead of 13 duplicate rows).
- **Issue 2 (Composite VLM Citation Audit):** `test_final_guard_passes_genuine_vlm_detection_citations`, `test_final_guard_flags_fabricated_vlm_detection_id` (verifies composite IDs `VLM-...:det_1` pass citation audit while fabricated IDs are flagged).
- **Issue 3 (Negative Query Scoping):** `test_vlm_detections_without_mission_id_returns_results`, `test_vlm_detections_with_wrong_mission_returns_empty` (verifies unlinked still images with `NULL` mission are queryable without falsely attributing them to `MISSION-001`).
- **Issue 4 (Temperature & Model Factory):** `test_model_factory_no_temperature_by_default`, `test_model_factory_passes_temperature_when_explicitly_set` (prevents `UserWarning: temperature` notices on fixed-sampling models).

### 6.2 Security Recommendation Tests (5 Tests)
- `test_system_prompt_includes_evidence_based_recommendations`: Confirms system prompt guides actionable follow-up recommendations.
- `test_loitering_alert_produces_appropriate_recommendation`: Verifies video review, badge log check, and guard dispatch recommendations.
- `test_repeated_vehicle_entries_produce_appropriate_recommendation`: Verifies entry manifest and access log verification recommendations.
- `test_recommendation_with_unsupported_citation_is_flagged`: Ensures fabricated frame citations in recommendations trigger citation audit warnings.
- `test_no_incident_query_does_not_fabricate_recommendation`: Asserts negative queries state absence clearly without inventing recommendations.

---

## 7. What Tests Prove and What They Do Not Prove

| Category | What the Test Suite Proves ✅ | What the Test Suite Does NOT Prove ❌ |
| :--- | :--- | :--- |
| **Code Integrity** | Python syntax, typing, Pydantic v2 schemas, and imports are fully functional. | Does not guarantee third-party Google Cloud API uptime or network latency. |
| **Agent Determinism** | Graph wiring, routing decisions, iteration bounds, and state reducers work deterministically. | Does not guarantee that Gemini's probabilistic reasoning will pick identical tools on arbitrary external prompts. |
| **Evidence Grounding** | Deduplication and citation audit logic deterministically catch known fabricated IDs. | Does not guarantee the LLM will not hallucinate facts in natural-language prose that omit ID tags. |
| **Database Integrity** | SQL schema, foreign keys, compound indexes, and idempotent writes operate correctly. | Does not guarantee that noisy real-world drone telemetry will strictly adhere to formatted JSON schemas. |


