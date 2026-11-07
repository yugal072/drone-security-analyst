# Drone Security Analyst Agent

> **FlytBase Technical Assignment — Agentic AI Engineer**  
> An evidence-grounded AI surveillance analyst combining simulated drone telemetry, multimodal Vision-Language Models (Gemini Vision), temporal context tracking, deterministic security rules, and a multi-turn LangGraph agent with deterministic citation verification.

---

## 1. Project Title & Overview

The **Drone Security Analyst Agent** is a full-stack AI surveillance prototype developed for automated industrial perimeter monitoring. Rather than requiring human operators to watch hours of video or parse noisy sensor logs, this system:
1. Ingests simulated drone video frames synchronized with spatial flight telemetry (GPS coordinates, altitude, zones, timestamps).
2. Analyzes still drone frames through Google Gemini Vision to extract structured visual captions and object attributes.
3. Reconstructs temporal object lifecycles across frames into continuous observation episodes.
4. Triggers deterministic security alerts (such as loitering and vehicle entry counting) without relying on opaque LLM guesses.
5. Indexes frames and observations in an embedded SQLite database for sub-millisecond retrieval.
6. Provides an interactive LangGraph AI Analyst Agent that answers complex investigation questions with verified evidence citations and actionable security recommendations.

---

## 2. Problem Statement

Industrial facilities, logistics hubs, and critical infrastructure sites face recurring security challenges:
- **Operator Fatigue:** Monitoring multiple video feeds manually leads to missed security incidents or delayed response.
- **Lack of Spatiotemporal Context:** Standalone motion detectors cannot differentiate between a worker walking past a gate and an unauthorized individual loitering for several minutes.
- **LLM Hallucination Risks:** Generic AI chatbots frequently invent timestamps, hallucinate license plates, or confuse isolated still frames with continuous multi-frame trajectories.
- **Unsearchable Video Footage:** Traditional NVR archives are unindexed, requiring tedious manual scrub-through to investigate past security questions.

This project solves these challenges by combining **deterministic rule evaluation** and **strict evidence-grounded agent workflows** to give operators factual, verifiable, and timely surveillance insights.

---

## 3. Key Features

- **Spatiotemporal Telemetry Synchronization:** Ingests video frames tied to exact drone GPS coordinates, altitude, zone boundaries, and timezone-aware ISO 8601 timestamps.
- **Multimodal Visual Perception:** Analyzes physical surveillance captures using Google Gemini Vision, structured Pydantic schemas, and conservative prompts (`PROMPT_VERSION = "1.0.1"`) that prevent motion hallucinations from single still captures.
- **Content-Addressable Caching:** Hashes image bytes with SHA-256 to eliminate redundant API calls while automatically invalidating cache when prompt versions change.
- **Temporal Context Management:** In-memory `ContextManager` groups raw observations into discrete episodes, using a 45-second continuity boundary to distinguish sustained presence from broken visits.
- **Deterministic Security Alerts:** Evaluates fixed rules (e.g. 60-second continuous loitering in `main_gate`) that fire consistently without LLM hallucination.
- **Sub-Millisecond Indexed Retrieval:** Composite B-tree indexes (`idx_frames_mission_timestamp`, `idx_frames_zone_timestamp`, `idx_observations_object_track`) achieve $< 3.5\text{ ms}$ query latency across 5,000 frames.
- **LangGraph Multi-Turn Analyst Agent:** StateGraph connecting 7 read-only database tools, SQLite session checkpointing, and an automated iteration cutoff (`MAX_TOOL_ITERATIONS = 5`).
- **Deterministic Grounding Audit:** A post-inference regex guard audits every cited frame ID (`FRAME-xxx`), alert ID (`MISSION-xxx|...`), and VLM detection ID (`VLM-...:det_1`), appending an explicit warning if unverified citations appear.
- **Actionable Operational Recommendations:** Generates structured operational next steps (cross-referencing badge swipes, inspecting gate delivery manifests, dispatching physical security) derived strictly from observed evidence.

---

## 4. Architecture Overview

```mermaid
flowchart TD
    subgraph Ingestion ["1. Data Ingestion & Perception"]
        Sim["demo_mission.json<br/>(Frames & Telemetry)"]
        Images["Raw Images<br/>(data/frames/*.png)"]
        VLM["Gemini Vision Analyzer<br/>(Pydantic Schemas + Cache)"]
    end

    subgraph Storage ["2. SQLite Evidence Store (data/drone_security.db)"]
        FramesTable["frames (indexed)"]
        ObsTable["observations (indexed)"]
        AlertsTable["alerts (indexed)"]
        VLMTable["vlm_detections (indexed)"]
    end

    subgraph RulesEngine ["3. Context & Deterministic Rules"]
        CtxMgr["ContextManager<br/>(45s Gap Continuity)"]
        Loitering["Loitering Rule<br/>(>=60s in main_gate)"]
        EntryCount["Vehicle Entry Counter<br/>(activity=entering)"]
    end

    subgraph Agent ["4. LangGraph AI Analyst Agent"]
        Graph["StateGraph Workflow"]
        Tools["7 Read-Only DB Tools"]
        Checkpointer[("agent_checkpoints.sqlite")]
        CitationGuard["Deterministic Citation Guard"]
    end

    subgraph User ["5. Security Operations Center"]
        Operator["Security Operator (CLI / Q&A)"]
    end

    Sim --> FramesTable
    Sim --> ObsTable
    Images --> VLM
    VLM --> VLMTable
    
    FramesTable --> CtxMgr
    ObsTable --> CtxMgr
    CtxMgr --> Loitering
    Loitering --> AlertsTable
    ObsTable --> EntryCount

    Storage --> Tools
    Tools --> Graph
    Graph <--> Checkpointer
    Graph --> CitationGuard
    CitationGuard --> Operator
```

> For exhaustive architectural deep-dives, entity-relationship diagrams, and sequence traces, see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 5. Technology Stack

- **Language & Runtime:** Python 3.12 (compatible with Python 3.11+)
- **Agent Orchestration:** LangGraph (`langgraph==1.2.20`), LangChain Core (`langchain-core==1.7.6`)
- **Agent Memory:** `langgraph-checkpoint-sqlite==3.1.3` (Thread-level conversation state)
- **Multimodal AI & LLM:** Google Gemini Vision & Gemini Chat (`google-genai>=2.34.0`, `langchain-google-genai==4.4.3`)
  - Primary Vision Model: `gemini-3.5-flash-lite` (configurable via `GEMINI_MODEL`)
  - Primary Agent Model: `gemini-3.5-flash-lite`
- **Data Validation & Schemas:** Pydantic v2 (`pydantic>=2.14.3`)
- **Relational Storage:** SQLite 3 with strict foreign key enforcement and composite B-tree indexes
- **Configuration & Environment:** `python-dotenv>=1.2.4`
- **Testing Framework:** Python standard library `unittest` (104 tests, 100% offline)

---

## 6. Repository Structure

```
drone-security-analyst/
│
├── app/                              # Core application package
│   ├── database.py                   # SQLite schema, connections, composite indexes
│   ├── ingestion.py                  # Telemetry & frame ingestion validator
│   ├── main.py                       # Pipeline runner for simulated missions
│   ├── repository.py                 # Idempotent database access layer
│   ├── rules.py                      # Deterministic loitering and vehicle entry rules
│   │
│   ├── agent/                        # LangGraph AI Analyst Agent
│   │   ├── checkpointer.py           # SQLite session checkpoint provider
│   │   ├── graph.py                  # StateGraph assembly & citation guard node
│   │   ├── model.py                  # ChatGoogleGenerativeAI factory
│   │   ├── prompts.py                # System prompt & recommendation guidelines
│   │   ├── state.py                  # AgentState schema & evidence reducers
│   │   └── tools.py                  # 7 read-only database tools
│   │
│   ├── context/                      # Temporal context management
│   │   ├── manager.py                # ContextManager with 45s episode segmentation
│   │   └── models.py                 # TrackContext, MissionContext, ObservationEpisode
│   │
│   └── perception/                   # Multimodal Gemini Vision perception
│       ├── gemini_analyzer.py        # Gemini client with retry & latency tracking
│       ├── ingestion.py              # Image batch ingestion with SHA-256 caching
│       ├── prompts.py                # Conservative still-frame perception prompts
│       └── schemas.py                # Pydantic schemas (FrameAnalysis, Detection)
│
├── data/                             # Data directory (isolated from benchmarks)
│   ├── agent_checkpoints.sqlite      # LangGraph conversation thread checkpoints
│   ├── drone_security.db             # Primary surveillance database
│   ├── benchmark/                    # Benchmark sandbox (isolated DB & results)
│   │   ├── scalability_benchmark.db  # Benchmark SQLite database
│   │   └── results/                  # scalability_results.json & .csv
│   ├── frames/                       # Real surveillance still frame captures
│   │   ├── manifest.json             # Frame metadata manifest
│   │   └── *.png                     # Sample surveillance image stills
│   └── scenarios/                    # Scenario inputs
│       └── demo_mission.json         # 12-frame benchmark scenario
│
├── docs/                             # Comprehensive project documentation
│   ├── README.md                     # Documentation hub index
│   ├── ARCHITECTURE.md               # Detailed architecture with 3 Mermaid diagrams
│   ├── FEATURE_SPECIFICATION.md      # Concise functional requirements & validation
│   ├── TESTING.md                    # Master testing specification & 23-test case table
│   ├── SCALABILITY_BENCHMARK.md      # 100/1,000/5,000-frame indexing benchmark
│   ├── FINAL_VALIDATION_REPORT.md    # End-to-end functional audit report
│   └── references/                   # Additional deep-dive architectural references
│
├── scripts/                          # Executable utility and CLI scripts
│   ├── analyze_images.py             # VLM frame ingestion CLI
│   ├── benchmark_scalability.py      # Reproducible SQLite indexing benchmark
│   ├── run_agent.py                  # One-shot and multi-turn interactive agent CLI
│   ├── show_mission_context.py       # Context visualizer
│   ├── test_gemini_vision.py         # Gemini API diagnostic check
│   └── verify_database.py            # Database integrity verifier
│
├── tests/                            # Automated test suite (104 tests)
│   ├── test_agent.py                 # Agent graph, tools, guards, Scenarios 1–5 (34 tests)
│   ├── test_benchmark.py             # Benchmark correctness & isolation (22 tests)
│   ├── test_context.py               # ContextManager & episode tests (13 tests)
│   ├── test_pipeline.py              # Ingestion & loitering rule tests (7 tests)
│   ├── test_repository.py            # SQL repository & schema tests (8 tests)
│   ├── test_vision.py                # Pydantic schema tests (4 tests)
│   └── test_vlm_ingestion.py         # VLM hashing & cache tests (16 tests)
│
├── .env.example                      # Template for environment variables
├── requirements.txt                  # Production dependencies
└── README.md                         # Main project documentation (this file)
```

---

## 7. Prerequisites

- **Operating System:** Windows 10/11, Linux, or macOS (PowerShell commands documented for Windows).
- **Python Version:** Python 3.11 or Python 3.12 installed and accessible via PATH.
- **SQLite:** Pre-installed with Python standard library (`sqlite3>=3.40`).
- **Google Gemini API Key:** Optional for offline simulation and automated tests; required for live VLM ingestion and live agent queries.

---

## 8. Environment Setup

### Step 1: Clone the repository and navigate into it
```powershell
cd D:\ml\drone-security-analyst
```

### Step 2: Create and activate a Python virtual environment
```powershell
# Create virtual environment
python -m venv .venv

# Activate virtual environment in PowerShell
.venv\Scripts\Activate.ps1
```

### Step 3: Install dependencies
```powershell
pip install -r requirements.txt
```

---

## 9. Configuration & Environment Variables

Copy the template configuration file:
```powershell
cp .env.example .env
```

Open `.env` in your text editor and configure your credentials:
```ini
# Google Gemini API credentials
GEMINI_API_KEY=your_gemini_api_key_here

# Vision model for image perception (default: gemini-3.5-flash-lite)
GEMINI_MODEL=gemini-3.5-flash-lite

# Agent model for natural language analysis (default: gemini-3.5-flash-lite)
GEMINI_AGENT_MODEL=gemini-3.5-flash-lite
```

*(Note: If you only wish to run the simulated mission pipeline and automated tests, an API key is not required).*

---

## 10. Dataset & Demo Mission Details

The repository includes two datasets designed for validation:

1. **Simulated Ground-Truth Mission (`data/scenarios/demo_mission.json`):**
   - **Mission ID:** `MISSION-001` (Drone `DRONE-01`, Site: Pune, Timezone: `Asia/Kolkata`)
   - **12 Synchronized Frames (`FRAME-001` to `FRAME-012`):**
     - Frames 001–003 (`00:00:00`–`00:01:00`): Person `person_01` standing continuously at `main_gate` for 60s (triggers **loitering alert**).
     - Frame 004 (`00:01:30`): `person_01` walking away.
     - Frames 005–007 (`12:00:00`–`12:02:00`): Blue vehicle `vehicle_01` enters, moves inside, and exits.
     - Frame 008 (`12:05:00`): Empty scene (`observations: []`).
     - Frame 009 (`12:15:00`): Blue vehicle `vehicle_01` enters a second time (**repeated entry**).
     - Frames 010–011 (`14:00:00`–`14:00:10`): Person `person_02` walking in unrestricted `warehouse`.
     - Frame 012 (`18:00:00`): Empty scene (`observations: []`).

2. **Surveillance Frame Imagery (`data/frames/`):**
   - 6 sample still images (`car_entering_gate.png`, `car_near_gate.png`, `man_near_gate.png`, etc.) indexed via `manifest.json`.

---

## 11. How to Run the Project

### A. Run the Simulated Ground-Truth Pipeline
Ingests `demo_mission.json`, verifies telemetry pairing, writes to `data/drone_security.db`, and evaluates security rules:
```powershell
.venv\Scripts\python.exe -m app.main
```

### B. Inspect Reconstructed Mission Context
Visualizes chronological tracks, observation episodes, and alert summaries:
```powershell
.venv\Scripts\python.exe scripts/show_mission_context.py
```

### C. Run the Multimodal VLM Perception Pipeline
Analyzes physical frames in `data/frames/` using Gemini Vision:
```powershell
# 1. Dry run (inspect discovered images and cache without calling Gemini API)
.venv\Scripts\python.exe scripts/analyze_images.py --dry-run

# 2. Analyze one image with safety limit (cost control)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1

# 3. Force re-analysis (bypasses SHA-256 database cache)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1 --force
```

### D. Verify Database Integrity
Sanity-checks record counts, foreign keys, and non-null constraints:
```powershell
.venv\Scripts\python.exe scripts/verify_database.py
```

---

## 12. How to Run the Analyst Agent

The agent operates via [`scripts/run_agent.py`](scripts/run_agent.py):

### One-Shot Investigation Query
```powershell
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --question "What security alerts occurred during this mission?"
```

### Interactive Multi-Turn Investigation (With Session Memory)
```powershell
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --thread-id session-operator-01 --interactive
```

*Example Multi-Turn Session:*
```
Operator > Which vehicles appeared during the mission?
Analyst  > Vehicle vehicle_01 (blue) entered the main gate in [FRAME-005] and [FRAME-009].

Operator > When did that vehicle appear?
Analyst  > Vehicle vehicle_01 appeared at 12:00:00 ([FRAME-005]), 12:00:30 ([FRAME-006]), 12:02:00 ([FRAME-007]), and 12:15:00 ([FRAME-009]).

Operator > Where was person_01 detected?
Analyst  > person_01 was observed standing in main_gate across [FRAME-001] to [FRAME-003], triggering a loitering alert.
```

---

## 13. How to Run Tests

The automated test suite runs **100% offline** with zero external API calls:

```powershell
# Run the complete test suite (104 tests)
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

```powershell
# Run only agent and scenario tests
.venv\Scripts\python.exe -m unittest tests/test_agent.py -v
```

> For the comprehensive test case matrix and testing methodology, see [`docs/TESTING.md`](docs/TESTING.md).

---

## 14. How to Run the Scalability Benchmark

The benchmark generates reproducible synthetic datasets (100, 1,000, and 5,000 frames) in an isolated database to measure insertion throughput and indexed query latency:

```powershell
# Execute the benchmark
.venv\Scripts\python.exe scripts/benchmark_scalability.py

# Validate generated JSON results
.venv\Scripts\python.exe -m json.tool data/benchmark/results/scalability_results.json
```

### Measured Benchmark Performance (Seed 42, Python 3.12, SQLite 3.49):

| Frames | Observations | Insert Time | Q1 (Mission+TS) | Q2 (Zone+TS) | Q3 (ObjType+Mission) | Correctness |
|---:|---:|---:|---:|---:|---:|:---:|
| **100** | 198 | 0.0024 s | 0.057 ms | 0.040 ms | 0.044 ms | ✅ 9/9 PASS |
| **1,000** | 2,025 | 0.0127 s | 0.507 ms | 0.358 ms | 0.381 ms | ✅ 9/9 PASS |
| **5,000** | 9,965 | 0.0624 s | 2.663 ms | 1.893 ms | 3.236 ms | ✅ 9/9 PASS |

> For full benchmark documentation, query plan outputs, and methodology, see [`docs/SCALABILITY_BENCHMARK.md`](docs/SCALABILITY_BENCHMARK.md).

---

## 15. Sample Outputs

### Ingestion Output (`.venv\Scripts\python.exe -m app.main`)
```
Simulated scenario ingested. No vision model and no live drone were used.
mission_id: MISSION-001
source: simulated_ground_truth
frames_ingested: 12
observations_stored: 10
alerts: 1
loitering: track_id=person_01 zone=main_gate start=2026-11-06T00:00:00+05:30 end=2026-11-06T00:01:00+05:30 duration_seconds=60 frames=FRAME-001,FRAME-002,FRAME-003
vehicle_entries: track_id=vehicle_01 count=2 frames=FRAME-005,FRAME-009
```

### Live Agent Incident Query Output (`scripts/run_agent.py`)
```markdown
Analyst >
Based on the ground-truth data for MISSION-001, the following security alert occurred:

### Observed Security Alert
- Alert ID: MISSION-001|loitering|person_01|main_gate|2026-11-06T00:00:00+05:30
- Event Type: Loitering
- Severity: Medium
- Track ID: person_01
- Zone: main_gate
- Duration: 60 seconds (2026-11-06T00:00:00+05:30 to 2026-11-06T00:01:00+05:30)
- Supporting Evidence Frames: [FRAME-001], [FRAME-002], [FRAME-003]

---

### Recommended Actions:
1. Review Video Footage: Examine frames [FRAME-001] through [FRAME-003] to assess the context of person_01 at main_gate.
2. Cross-Reference Access Logs: Check visitor logs or badge swipes for 00:00:00–00:01:00 to verify authorization.
3. Property Security Verification: If authorization cannot be confirmed, dispatch on-site security personnel for physical inspection.
```

---

## 16. AI Tools Used During Development

In accordance with FlytBase's commitment to transparent AI engineering practices, here is an honest summary of how AI tools assisted development:

1. **Architecture Exploration:**
   - Evaluated design alternatives for decoupled surveillance pipelines, comparing standalone microservices vs. a unified Python package with clean module boundaries.
   - Designed the epistemic separation between ground-truth observations and single still-frame VLM predictions.

2. **LangGraph StateGraph & Tool Integration:**
   - Assisted with assembling the LangGraph state machine, reducer definitions (`merge_evidence`, `append_errors`), and SQLite checkpointer configuration.
   - Implemented the deterministic regex-based citation audit guard (`final_guard_node`) to automatically detect and flag unverified citations.

3. **Database Schema & Index Optimization:**
   - Designed composite indexes for temporal range queries (`(mission_id, timestamp)`, `(zone, timestamp)`).
   - Designed the isolated synthetic scalability benchmark script to demonstrate sub-millisecond retrieval without altering production data.

4. **Test Suite Generation & Edge Case Discovery:**
   - Generated unit test scenarios for broken observation episodes (gaps $> 45$s, zone transitions, walking interruptions).
   - Created mock fixtures for Gemini Vision and LangGraph tools, ensuring the complete 104-test suite runs 100% offline.

5. **Human Inspection & Critical Verifications:**
   - All AI-suggested code was manually inspected, tested, and validated.
   - Identified and corrected key bugs, including zone correctness check logic (`cnt >= 0`), composite VLM citation regex parsing, and prompt-version deduplication in tool contracts.

---

## 17. Known Limitations

- **Single-Writer SQLite:** SQLite is embedded and single-writer. In production multi-drone environments with concurrent high-frequency frame streams, a client-server relational store (e.g. PostgreSQL with TimescaleDB) would be required.
- **Discrete Sampling Gaps:** Drone frames sampled at 30-second intervals prove an object was present at sample times; they do not mathematically prove continuous stationary posture between samples.
- **Uncalibrated VLM Metadata on Sample Images:** The six downloaded images in `data/frames/` currently have `NULL` mission, zone, and timestamp metadata. The system properly isolates them from ground-truth mission tracking, but true multi-camera re-identification would require cross-frame visual embeddings (e.g. OSNet/DeepSORT).
- **Offline Mocked vs Live Agent Execution:** Automated regression tests (`unittest discover`) use deterministic mocks to guarantee $0 cost and 100% offline reliability. Live Gemini API execution is supported via `scripts/run_agent.py` and requires a configured `GEMINI_API_KEY`.
