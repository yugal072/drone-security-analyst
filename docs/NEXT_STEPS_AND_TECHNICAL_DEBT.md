# Next Steps and Technical Debt

This document catalogs the known architectural limitations, technical debt, and recommended future roadmap for the Drone Security Analyst prototype.

Items are categorized by priority: **Critical**, **High**, **Medium**, and **Low**.

---

## Priority Matrix

```mermaid
quadrantChart
    title Technical Debt vs Implementation Effort
    x-axis Low Effort --> High Effort
    y-axis Low Impact --> High Impact
    quadrant-1 Strategic Roadmap
    quadrant-2 Quick Wins
    quadrant-3 Low Priority
    quadrant-4 Architectural Rework
    "Git Commit All Untracked Code": [0.1, 0.95]
    "Process Remaining 5 Images": [0.2, 0.85]
    "Populate Image Manifest Metadata": [0.35, 0.8]
    "Single-Transaction Mission Ingestion": [0.3, 0.55]
    "Track ID Regex Citation Audit": [0.25, 0.5]
    "Cross-Image VLM Object Tracking": [0.85, 0.9]
    "Rules Engine for Vision Detections": [0.75, 0.8]
    "Live Video & RTSP Ingestion": [0.95, 0.75]
    "Legacy Detection ID DB Migration": [0.2, 0.3]
```

---

## 1. Critical Priority (Immediate Action Required)

### 1.1 Git Version Control Commit
- **Status:** All VLM perception code (`app/perception/`), LangGraph agent code (`app/agent/`), context management (`app/context/`), CLI tools, tests, and documentation are currently **untracked or unstaged** in Git. Only two baseline commits exist in history.
- **Impact:** Risk of catastrophic work loss or merge conflicts if working across multiple machines or accounts.
- **Action:** Create a comprehensive, well-structured Git commit checkpointing the complete working state.

---

## 2. High Priority (Core Functional Gaps)

### 2.1 Process Remaining 5 Images with Gemini Vision
- **Status:** Only 1 of the 6 benchmark images in `data/frames/` (`car_entering_gate.png`) has been analyzed through Gemini Vision. The other 5 images (`person_loitering_gate.png`, `person_walking.png`, `warehouse_activity.png`, `vehicle_exit.png`, etc.) have not yet been processed.
- **Impact:** The VLM database currently only contains vehicle detections at the gate, limiting the range of vision queries.
- **Action:** Execute:
  ```powershell
  .venv\Scripts\python.exe scripts/analyze_images.py --limit 5
  ```

### 2.2 Calibrate Image Manifest Metadata
- **Status:** In [`data/frames/manifest.json`](../data/frames/manifest.json), all 6 image entries currently have `mission_id`, `frame_id`, `captured_at`, `zone`, `latitude`, `longitude`, and `altitude_m` set to `null`.
- **Impact:** Detections from these images cannot be queried by site zone, mission, or timestamp. In queries filtering by `mission_id="MISSION-001"`, VLM detections return 0 results.
- **Action:** Update `manifest.json` with calibrated mission IDs, zones (e.g. `main_gate`, `warehouse`), and valid ISO 8601 timestamps.

### 2.3 Cross-Image Object Tracking for VLM Detections
- **Status:** Detections in analyzed images are strictly scoped to single frames (`det_1`, `det_2`). There is no mechanism to determine if a white truck seen in `car_entering_gate.png` is the same vehicle seen in `vehicle_exit.png`.
- **Impact:** The agent cannot track visual entities across still frames without relying on pre-labeled ground truth.
- **Action:** Implement a visual feature embedding and association layer (e.g. cosine similarity over visual embeddings or spatial-temporal proximity matching) in `app/context/`.

---

## 3. Medium Priority (Robustness and Safety Refinements)

### 3.1 Single-Transaction Scenario Ingestion
- **Status:** [`validate_scenario()`](../app/ingestion.py#L48) validates the entire scenario JSON up-front. However, [`ingest_mission()`](../app/ingestion.py#L94) calls repository insertion functions individually, each opening its own SQLite transaction scope.
- **Impact:** If an unexpected OS or disk failure occurs midway through inserting a valid scenario, earlier frames remain committed while later ones are omitted, leaving a partially ingested mission.
- **Action:** Refactor `ingest_mission()` so that the entire mission, frames, and observations are committed inside a single, unified `connection_scope()`.

### 3.2 Track ID Citation Audit in `final_guard_node`
- **Status:** [`final_guard_node`](../app/agent/graph.py#L127) uses regular expressions to audit `FRAME-...`, `MISSION-...|...`, and `VLM-...` citations. Although `track_ids` (e.g. `person_01`, `vehicle_01`) are registered in `evidence_refs["track_ids"]`, the guard does not actively parse or audit natural-language citations of track IDs.
- **Impact:** If the model hallucinates `person_99`, the guard does not flag it unless it also hallucinates an invalid frame ID.
- **Action:** Add a regex pattern (e.g. `r"\b(?:person|vehicle)_\d{2,}\b"`) to audit cited track identifiers against `evidence_refs["track_ids"]`.

### 3.3 Multi-Turn Evidence Scoping
- **Status:** In multi-turn sessions under the same `thread_id`, the `merge_evidence` reducer accumulates evidence across turns without resetting.
- **Impact:** In turn 5, an answer might cite a frame retrieved in turn 1 without triggering a citation warning, even if the model did not retrieve that frame during the current turn.
- **Action:** Consider introducing turn-scoped vs. thread-scoped evidence registries in `AgentState`.

### 3.4 Security Rules Engine for Vision Detections
- **Status:** Deterministic security rules in [`app/rules.py`](../app/rules.py) (loitering and entry counting) operate exclusively on the ground-truth `observations` table.
- **Impact:** No alerts can be generated directly from real imagery analyzed by Gemini Vision.
- **Action:** Once image manifest metadata and cross-frame tracking are established, extend `detect_loitering` to accept calibrated VLM detections.

---

## 4. Low Priority (Code Quality and Submission Polish)

### 4.1 CLI Argument for Evidence Database Path
- **Status:** [`scripts/run_agent.py`](../scripts/run_agent.py) exposes `--checkpoint-db` for the LangGraph checkpointer, but does not expose a `--db-path` argument for the primary surveillance database (`drone_security.db`), relying on module defaults.
- **Action:** Add `--db-path` to `build_parser()` to allow operators to point the agent to alternate surveillance databases easily.

### 4.2 Standardize Legacy Detection Primary Keys in SQLite
- **Status:** In `data/drone_security.db`, the 5 detections from prompt version 1.0.0 use legacy bare primary keys (`det_1` through `det_5`), while prompt version 1.0.1 uses composite primary keys (`VLM-...:det_1`).
- **Action:** Write a simple one-off database migration script updating the 5 legacy rows to use composite keys.

### 4.3 Assignment Submission Deliverables
- **Status:** Required deliverables for the FlytBase Agentic AI Engineer technical assignment include:
  - Architecture PDF report.
  - 5-minute narrated demo video walkthrough.
  - AI-assisted development disclosure.
- **Action:** Prepare the written submission report and presentation deck.

---

## Related Documentation

- [Project Overview](./PROJECT_OVERVIEW.md) — High-level goals, current workflows, and boundaries.
- [System Architecture](./SYSTEM_ARCHITECTURE.md) — Explains the component interactions.
- [Testing and Validation](./TESTING_AND_VALIDATION.md) — How current features are tested.

