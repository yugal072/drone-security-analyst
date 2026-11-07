# Drone Security Analyst — Documentation Hub

Welcome to the technical documentation hub for the **Drone Security Analyst Agent** (FlytBase Agentic AI Engineer technical assignment).

This documentation suite is organized into five modular phases designed to take an engineer from initial project orientation to deep architectural understanding, runtime tracing, debugging, and future roadmap planning.

---

## 🗺️ Documentation Index

```mermaid
flowchart TD
    HUB["docs/README.md<br/>(Documentation Hub)"]

    subgraph P1 ["Phase 1: Project Fundamentals"]
        FS["FEATURE_SPECIFICATION.md<br/>Requirements & Acceptance Criteria"]
        OV["PROJECT_OVERVIEW.md<br/>Purpose, Capabilities, Boundaries"]
        GL["DEVELOPER_GLOSSARY.md<br/>Surveillance & AI Terms in Plain English"]
    end

    subgraph P2 ["Phase 2: Architecture & Workflow"]
        AR["ARCHITECTURE.md<br/>Components, DB Schema & Data Flow"]
        AE["AGENT_EXECUTION_FLOW.md<br/>Graph Construction vs. Runtime Tracing"]
        ED["ENGINEERING_DECISIONS.md<br/>Design Rationale & Trade-offs"]
    end

    subgraph P3 ["Phase 3: Implementation Details"]
        TS["TOOLS_AND_DATA_SOURCES.md<br/>7 Read-Only DB Tools & Provenance"]
        MV["MODEL_AND_VLM_INTEGRATION.md<br/>Gemini Vision VLM & Agent LLM Factory"]
    end

    subgraph P4 ["Phase 4: Debugging & Quality"]
        TM["TESTING.md<br/>104 Offline Tests, Regressions & Scenarios"]
        VR["FINAL_VALIDATION_REPORT.md<br/>Audit & End-to-End Validation Evidence"]
        SB["SCALABILITY_BENCHMARK.md<br/>SQLite Indexing & Retrieval Benchmark"]
        BF["BUG_FIXES_AND_CHANGELOG.md<br/>4 Live Issues, Root Causes & Fixes"]
    end

    subgraph P5 ["Phase 5: Operations & Submission"]
        RB["RUNBOOK_AND_DEBUGGING.md<br/>PowerShell Commands & Troubleshooting"]
        SC["SUBMISSION_CHECKLIST.md<br/>Pre-Flight Repository & Demo Verification"]
        DM["docs/demo/<br/>Video Narration Scripts & Email Draft"]
        TD["NEXT_STEPS_AND_TECHNICAL_DEBT.md<br/>Prioritized Gaps & Roadmap"]
    end

    HUB --> P1
    HUB --> P2
    HUB --> P3
    HUB --> P4
    HUB --> P5
```

---

## 📚 Guide by Phase

### Phase 1: Project Fundamentals
- [**Feature Specification (`FEATURE_SPECIFICATION.md`)**](./FEATURE_SPECIFICATION.md) *(Canonical)*
  *Authoritative feature specification defining the 3 core functional requirements, system boundaries, and 10 formal acceptance criteria mapped to automated tests.*
- [**Project Overview (`PROJECT_OVERVIEW.md`)**](./PROJECT_OVERVIEW.md)
  *What the project is, what it does today, three core workflows (Simulated Mission, Image Perception, Historical Question Answering), high-level design, and system boundaries.*
- [**Developer Glossary (`DEVELOPER_GLOSSARY.md`)**](./DEVELOPER_GLOSSARY.md)
  *Clear, plain-language definitions of all technical terms (Telemetry, Observations, Tracks, Episodes, VLM, Checkpointer, Reducer, Evidence Provenance) with exact source code references.*

### Phase 2: Architecture and Execution Flow
- [**Architecture Specification (`ARCHITECTURE.md`)**](./ARCHITECTURE.md) *(Canonical)*
  *Comprehensive architecture specification covering data ingestion, perception, SQLite persistence & indexing, context management, deterministic rules, LangGraph agent, component boundary matrix, and 3 Mermaid diagrams.*
- [**Agent Execution Flow (`AGENT_EXECUTION_FLOW.md`)**](./AGENT_EXECUTION_FLOW.md)
  *The core LangGraph guide: explains Graph Structure vs. Graph State, Stage A (Graph Construction & Compilation), Stage B (Runtime Execution Flow), deep dives into all 4 nodes, routing logic, and checkpointing persistence.*
- [**Engineering Decisions (`ENGINEERING_DECISIONS.md`)**](./ENGINEERING_DECISIONS.md)
  *Defends key technical choices (Gemini Vision selection, Pydantic structured output, dual data layer separation, in-memory sliding window, compound SQLite indexing).*

### Phase 3: Implementation Details
- [**Tools and Data Sources (`TOOLS_AND_DATA_SOURCES.md`)**](./TOOLS_AND_DATA_SOURCES.md)
  *Exhaustive specification of the 7 read-only database tools (`get_mission_context`, `get_object_history`, `get_alerts`, `search_ground_truth_observations`, `search_vlm_detections`, `search_frames`, `get_database_summary`), input contracts, and provenance dictionaries.*
- [**Model and VLM Integration (`MODEL_AND_VLM_INTEGRATION.md`)**](./MODEL_AND_VLM_INTEGRATION.md)
  *Details the Gemini multimodal perception engine (`google-genai`), Pydantic schema validation (`RawFrameAnalysis`), prompt versioning (`1.0.1`), model factory (`get_agent_model`), and fixed-sampling temperature handling.*

### Phase 4: Debugging and Testing
- [**Testing Specification & Matrix (`TESTING.md`)**](./TESTING.md) *(Canonical)*
  *Master testing specification, unit/integration/mock strategies, 23-test case master table, 9 bug regression tests, 5 recommendation tests, and 5 live operational scenarios.*
- [**Final Functional Audit & Validation (`FINAL_VALIDATION_REPORT.md`)**](./FINAL_VALIDATION_REPORT.md) *(Canonical)*
  *Comprehensive audit of the FlytBase assignment requirements, component inspection, 5 end-to-end scenario outcomes, benchmark metrics, and readiness assessment.*
- [**Scalability Benchmark (`SCALABILITY_BENCHMARK.md`)**](./SCALABILITY_BENCHMARK.md) *(Canonical)*
  *Reproducible SQLite indexing benchmark across 100, 1,000, and 5,000 frames measuring insertion rates, query plan index verification, and isolated DB performance.*
- [**Bug Fixes and Changelog (`BUG_FIXES_AND_CHANGELOG.md`)**](./BUG_FIXES_AND_CHANGELOG.md)
  *Engineering analysis of the 4 live issues discovered and resolved: VLM deduplication (`latest_only`), composite detection ID citation warnings, NULL mission IDs in VLM records, and the temperature warning.*

### Phase 5: Operations and Submission
- [**Runbook and Debugging (`RUNBOOK_AND_DEBUGGING.md`)**](./RUNBOOK_AND_DEBUGGING.md)
  *Practical PowerShell commands for virtual environment setup, pipeline execution, context inspection, image analysis, agent queries, and troubleshooting common errors (WinError 32, API rate limits, grounding warnings).*
- [**Submission Checklist (`SUBMISSION_CHECKLIST.md`)**](./SUBMISSION_CHECKLIST.md)
  *Step-by-step sign-off checklist covering repository cleanliness, private repository configuration, collaborator invite (`assignments@flytbase.com`), and deliverable checks.*
- [**Demonstration Materials (`docs/demo/`)**](./demo/)
  *Contains video scripts ([`VIDEO_1`](./demo/VIDEO_1_VIDEO_PROCESSING_SCRIPT.md), [`VIDEO_2`](./demo/VIDEO_2_AI_ANALYST_SCRIPT.md), [`VIDEO_3`](./demo/VIDEO_3_SCALABILITY_SCRIPT.md)), [`RECORDING_CHECKLIST.md`](./demo/RECORDING_CHECKLIST.md), and the ready-to-send [`SUBMISSION_EMAIL.md`](./demo/SUBMISSION_EMAIL.md).*
- [**Next Steps and Technical Debt (`NEXT_STEPS_AND_TECHNICAL_DEBT.md`)**](./NEXT_STEPS_AND_TECHNICAL_DEBT.md)
  *Prioritized roadmap (Critical, High, Medium, Low) covering Git commits, processing remaining images, manifest metadata calibration, cross-frame tracking, and assignment submission tasks.*
- [**Archive (`docs/archive/`)**](./archive/)
  *Preserved early development artifacts and intermediate handoff notes (`legacy_feature_spec.md`, `legacy_system_architecture.md`, `legacy_testing_and_validation.md`, `PROJECT_HANDOFF.md`, `NEXT_SESSION_PROMPT.md`).*

---

## ⚡ Quick Reference Commands (Windows PowerShell)

```powershell
# 1. Activate Virtual Environment
.venv\Scripts\Activate.ps1

# 2. Run Simulated Surveillance Pipeline
python -m app.main

# 3. Run All 104 Automated Tests Offline
python -m unittest discover -s tests -v

# 4. Run Reproducible Scalability Benchmark
python scripts/benchmark_scalability.py

# 5. Ask a Question to the LangGraph Analyst
python scripts/run_agent.py --mission-id MISSION-001 --question "Were there any loitering incidents?"

# 6. Start an Interactive Chat Session with Memory
python scripts/run_agent.py --mission-id MISSION-001 --thread-id session-operator-01 --interactive
```
