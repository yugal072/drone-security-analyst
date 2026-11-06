# Drone Security Analyst Agent — Project Handoff

> **Last verified:** 2026-11-06T10:15+05:30
> **All 48 tests pass.** Ground-truth pipeline, Context Management, VLM ingestion, vision schema, CLI, and caching tests confirmed.

---

## 1. Project Overview

### Business Problem

An industrial property owner needs automated security monitoring from drone surveillance. Instead of watching hours of footage manually, this system processes drone video frames, ties each frame to the drone's position and time, detects security events through deterministic rules, and keeps the record searchable for later investigation.

### FlytBase Assignment Context

This is a technical hiring assignment for the **Agentic AI Engineer** role at FlytBase. The assignment requires building a Python prototype that:

1. Processes simulated drone video-frame descriptions and telemetry.
2. Analyses image content using a Vision-Language Model (VLM).
3. Generates contextual object observations and security alerts.
4. Indexes individual frames with timestamps and metadata in a database.
5. Provides an agent interface for historical queries.
6. Includes tests, README, architecture documentation, a PDF report, and narrated demo video.
7. Documents AI-assisted development honestly.

### Submission Deliverables (Required)

| Deliverable | Status |
|---|---|
| Working Python prototype | ✅ Implemented |
| Simulated frame processing | ✅ Implemented and tested |
| VLM image analysis | ✅ Implemented (Gemini Vision) |
| SQLite database with indexing | ✅ Implemented |
| Security event detection | ✅ Loitering + vehicle entry counting |
| Context Management Module | ✅ Implemented and tested (`app/context/`) |
| Agent interface (LangGraph) | ❌ Planned next task |
| Unit and integration tests | ✅ 48 tests passing |
| README | ✅ Written |
| Architecture documentation | ✅ Written |
| PDF report | ❌ Not yet created |
| Narrated demo video | ❌ Not yet recorded |
| AI-assistance documentation | ❌ Not yet formalized |

---

## 2. Current Architecture

### Data Flow

```mermaid
flowchart TD
    subgraph sim ["Simulated Ground-Truth Pipeline"]
        scenario["demo_mission.json"] --> ingestion["app/ingestion.py"]
        ingestion --> repo["app/repository.py"]
        repo --> db[(SQLite DB)]
        db --> rules["app/rules.py"]
        rules --> alerts["Alerts → DB"]
    end

    subgraph vlm ["VLM Perception Pipeline"]
        images["data/frames/*.png"] --> manifest["manifest.json"]
        manifest --> vlm_ingest["app/perception/ingestion.py"]
        vlm_ingest --> gemini["GeminiVisionAnalyzer"]
        gemini --> vlm_repo["VLM Repository Functions"]
        vlm_repo --> db
    end

    subgraph planned ["Planned — Not Implemented"]
        agent["LangGraph Agent"]
        db -.-> agent
    end
```

### Two Completely Separate Data Layers

1. **Simulated Ground-Truth Layer** — `missions`, `frames`, `observations`, `alerts` tables.
   - Fed by `data/scenarios/demo_mission.json`.
   - Objects have persistent `track_id` values supplied in the scenario file.
   - Security rules operate deterministically on this layer.

2. **VLM Perception Layer** — `vlm_frame_analyses`, `vlm_detections` tables.
   - Fed by real images in `data/frames/`.
   - Objects receive frame-scoped detection IDs (`det_1`, `det_2`), NOT persistent cross-frame tracks.
   - No security rules currently operate on this layer.

The two layers share the same SQLite database file but have **no foreign-key relationships** between them.

---

## 3. Complete Project Folder Structure

```
drone-security-analyst/
├── .env                          # Real API key (git-ignored, never committed)
├── .env.example                  # Placeholder template for .env
├── .gitignore                    # Ignores .venv/, __pycache__/, *.pyc, .env, data/*.db
├── README.md                     # Quick-start guide
├── requirements.txt              # google-genai, python-dotenv, pydantic
│
├── app/
│   ├── __init__.py               # Empty package marker
│   ├── database.py               # SQLite schema (6 tables), migrations, connection helpers
│   ├── repository.py             # All insert/query/search functions for both data layers
│   ├── ingestion.py              # Simulated scenario validation and loading
│   ├── rules.py                  # Deterministic security rules (loitering, vehicle entries)
│   ├── main.py                   # CLI entry point for simulated pipeline
│   │
│   ├── context/
│   │   ├── __init__.py           # Context package re-exports
│   │   ├── models.py             # TrackContext, ObservationEpisode, MissionContext models
│   │   └── manager.py            # ContextManager: chronological streaming & SQLite rebuild
│   │
│   └── perception/
│       ├── __init__.py            # Package re-exports
│       ├── schemas.py             # Pydantic models: Detection, RawFrameAnalysis, FrameAnalysis
│       ├── prompts.py             # System/user prompts, PROMPT_VERSION constant
│       └── gemini_analyzer.py     # GeminiVisionAnalyzer class (lazy client, caching, structured output)
│
├── data/
│   ├── drone_security.db         # Live SQLite database (git-ignored)
│   ├── scenarios/
│   │   ├── demo_mission.json     # 12-frame simulated mission with 10 observations
│   │   └── README.md             # Scenario format documentation
│   └── frames/
│       ├── manifest.json         # Image catalogue (6 entries, metadata all null)
│       ├── car_entering_gate.png # ~1.7 MB
│       ├── car_near_gate.png     # ~1.5 MB
│       ├── man_3.png             # ~631 KB
│       ├── man_near_gate.png     # ~1.6 MB
│       ├── man_photo_2.png       # ~605 KB
│       └── men_near_warehouse.png # ~1.2 MB
│
├── docs/
│   ├── architecture.md           # System architecture documentation
│   ├── feature_spec.md           # Functional requirements specification
│   ├── PROJECT_HANDOFF.md        # THIS FILE — canonical handoff document
│   ├── ENGINEERING_DECISIONS.md  # Architecture decision records
│   ├── LEARNING_NOTES.md         # Beginner-friendly concept explanations
│   └── NEXT_SESSION_PROMPT.md    # Copy-paste prompt for next AI assistant
│
├── scripts/
│   ├── analyze_images.py         # CLI for VLM frame perception
│   ├── show_mission_context.py   # Reconstructs and inspects mission & track context
│   ├── test_gemini_vision.py     # One-image Gemini smoke test (requires API key)
│   └── verify_database.py        # Database inspection utility
│
└── tests/
    ├── test_context.py           # 11 ContextManager & lifecycle episode unit tests
    ├── test_pipeline.py          # 5 end-to-end pipeline tests
    ├── test_repository.py        # 4 repository layer tests
    ├── test_vision.py            # 8 vision module tests (mocked)
    └── test_vlm_ingestion.py     # 20 VLM ingestion/cache/CLI tests (mocked)
```

---

## 4. Source File Descriptions

### Core Application (`app/`)

| File | Purpose |
|---|---|
| `database.py` | Defines the complete SQLite schema (6 tables + indexes), `connect()` with foreign key enforcement, `connection_scope()` context manager, `migrate_database_if_needed()` for alerts table evolution, `initialize_database()` entry point. |
| `repository.py` | All data access functions: `insert_mission()`, `insert_frame()`, `insert_observation()`, `insert_alert()`, `search_frames()`, `list_observations()`, `get_object_history()`, `get_alerts()`, `get_database_summary()`. Also VLM functions: `insert_vlm_analysis()`, `get_vlm_analysis_by_hash()`, `get_vlm_detections()`, `search_vlm_detections()`, `get_vlm_summary()`. |
| `ingestion.py` | `load_scenario()` reads JSON. `validate_scenario()` checks all required fields, timestamps, and observation track_ids before any DB write. `ingest_mission()` stores validated data. |
| `rules.py` | `detect_loitering()`: scans observations by track_id, groups consecutive standing-at-main_gate observations into episodes (breaking on activity change, zone change, or >45s gap), fires alert when episode duration ≥60s. `count_vehicle_entries()`: counts activity=entering observations for a track. |
| `main.py` | CLI entry point (`python -m app.main`). Runs `ingest_mission()` → `detect_loitering()` → `count_vehicle_entries()`, prints summary. |

### Perception Module (`app/perception/`)

| File | Purpose |
|---|---|
| `schemas.py` | Pydantic models: `ObjectType` enum, `ObjectActivity` enum, `Detection` model (with `detection_id`, `object_type`, `color`, `activity`, `confidence`, `visual_evidence`), `RawFrameAnalysis` (Gemini response contract), `FrameAnalysis` (with execution metadata). |
| `prompts.py` | `PROMPT_VERSION = "1.0.1"`. `SYSTEM_INSTRUCTION` with conservative still-frame activity rules, deduplication requirements, factual evidence requirements. `USER_PROMPT`. `get_perception_prompt()` returns the pair. |
| `gemini_analyzer.py` | `GeminiVisionAnalyzer` class. Lazy client initialization via `_get_client()`. In-memory cache keyed by file path. `analyze_image()` validates file, reads bytes, calls Gemini with structured JSON output schema, parses via Pydantic, assigns scoped `det_N` IDs. Supports `.png`, `.jpg`, `.jpeg`, `.webp`. |
| `ingestion.py` | `compute_image_hash()` (SHA-256). `load_and_validate_manifest()` with path traversal guard. `ingest_vlm_frames()` orchestrates: manifest → hash → cache check → Gemini call (with 1 retry) → atomic DB insert. |

### Scripts

| File | Purpose |
|---|---|
| `scripts/analyze_images.py` | CLI for VLM pipeline. Flags: `--manifest`, `--directory`, `--db`, `--limit` (default 1), `--all` + `--confirm-all`, `--dry-run`, `--force`. `--directory` takes precedence over `--manifest`. |
| `scripts/test_gemini_vision.py` | Standalone smoke test sending one image to Gemini. Requires real API key. |
| `scripts/verify_database.py` | Prints database table counts and sample data. |

---

## 5. Database Schema

### Ground-Truth Tables

```sql
-- missions: 1 row (MISSION-001)
CREATE TABLE missions (
    mission_id TEXT PRIMARY KEY,
    drone_id TEXT NOT NULL,
    mission_date TEXT NOT NULL,
    timezone TEXT NOT NULL,
    source TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);

-- frames: 12 rows (FRAME-001 through FRAME-012)
CREATE TABLE frames (
    frame_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id),
    drone_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,      -- ISO 8601 with timezone
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    altitude_m REAL NOT NULL,
    zone TEXT NOT NULL,
    description TEXT NOT NULL,
    image_path TEXT NULL,
    created_at TEXT NOT NULL
);

-- observations: 10 rows (2 frames are empty)
CREATE TABLE observations (
    observation_id TEXT PRIMARY KEY,
    frame_id TEXT NOT NULL REFERENCES frames(frame_id),
    object_type TEXT NOT NULL,    -- 'person' or 'vehicle'
    track_id TEXT NOT NULL,       -- persistent cross-frame identity
    color TEXT NULL,
    activity TEXT NOT NULL,       -- 'standing', 'walking', 'entering', etc.
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    UNIQUE (frame_id, track_id)
);

-- alerts: 1 row (loitering alert for person_01)
CREATE TABLE alerts (
    alert_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id),
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    track_id TEXT NULL,
    zone TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NULL,
    triggered_at TEXT NULL,
    resolved_at TEXT NULL,
    duration_seconds REAL,
    evidence_frame_ids TEXT NOT NULL,   -- JSON array of frame_id strings
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (mission_id, event_type, track_id, zone, start_time)
);
```

### VLM Tables

```sql
-- vlm_frame_analyses: 2 rows (same image, two prompt versions)
CREATE TABLE vlm_frame_analyses (
    analysis_id TEXT PRIMARY KEY,
    image_name TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_hash TEXT NOT NULL,          -- SHA-256
    caption TEXT NOT NULL,
    model_name TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    latency_ms REAL,
    mission_id TEXT NULL,              -- null for downloaded images
    frame_id TEXT NULL,
    captured_at TEXT NULL,
    zone TEXT NULL,
    latitude REAL NULL,
    longitude REAL NULL,
    altitude_m REAL NULL,
    processed_at TEXT NOT NULL,
    status TEXT NOT NULL,              -- 'success' or 'failed'
    error_message TEXT NULL,
    UNIQUE (image_hash, model_name, prompt_version)
);

-- vlm_detections: 13 rows total (5 from v1.0.0, 8 from v1.0.1)
CREATE TABLE vlm_detections (
    detection_id TEXT PRIMARY KEY,     -- globally unique: "{analysis_id}:det_{N}"
    analysis_id TEXT NOT NULL REFERENCES vlm_frame_analyses(analysis_id),
    object_type TEXT NOT NULL,
    color TEXT NULL,
    activity TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    visual_evidence TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

---

## 6. Current Database State (Verified 2026-11-06)

### Ground-Truth Layer

| Table | Count |
|---|---|
| missions | 1 |
| frames | 12 |
| observations | 10 |
| alerts | 1 |

The single alert is a **loitering** event for `person_01` at `main_gate`, spanning 90 seconds (FRAME-001 through FRAME-004).

### VLM Layer

| Table | Count |
|---|---|
| vlm_frame_analyses | 2 |
| vlm_detections | 13 |

**Analysis 1** (prompt v1.0.0):
- `analysis_id`: `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.0`
- Image: `car_entering_gate.png`
- Model: `gemini-3.5-flash-lite`
- Prompt version: `1.0.0`
- Caption: "Aerial view of an industrial facility entrance with a white pickup truck..."
- 5 detections, all vehicles. Detection IDs are bare `det_1`..`det_5` (legacy format before the namespacing fix).
- The lead vehicle was classified with `activity: "entering"` — this was a known prompt weakness addressed in v1.0.1.

**Analysis 2** (prompt v1.0.1):
- `analysis_id`: `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1`
- Image: `car_entering_gate.png` (same image, same hash)
- Model: `gemini-3.5-flash-lite`
- Prompt version: `1.0.1`
- Caption: "An industrial facility exterior view showing a white pickup truck..."
- 8 detections, all vehicles. Detection IDs use the new namespaced format `{analysis_id}:det_{N}`.
- The lead vehicle now has `activity: "unknown"` — correctly reflecting prompt v1.0.1's conservative still-frame discipline.

> [!IMPORTANT]
> Both analyses coexist in the database because they have different `prompt_version` values in the unique key `(image_hash, model_name, prompt_version)`. This is by design — changing the prompt version creates a new cache entry rather than overwriting the old one. Only `--force` with the **same** prompt version replaces an existing entry.

### Known Inconsistency

The user reported: "The first analysis produced five detections. After a prompt refinement, a forced analysis produced one detection. A subsequent forced analysis produced eight detections."

**Verified actual state:** The database contains exactly 2 analyses (5 detections for v1.0.0 and 8 detections for v1.0.1). The "one detection" intermediate state was likely a transient result from a Gemini API call during prompt iteration that was subsequently replaced by `--force`. There is no record of a one-detection analysis in the current database.

### Model Configuration

| Setting | Actual Value | Source |
|---|---|---|
| `GEMINI_API_KEY` | Configured in `.env` | Runtime environment |
| `GEMINI_MODEL` (`.env`) | `gemini-3.5-flash-lite` | `.env` file |
| `GEMINI_MODEL` (`.env.example`) | `gemini-3.8-flash` | Placeholder only |
| Default in code | `gemini-3.5-flash-lite` | `gemini_analyzer.py` line 33 |
| `PROMPT_VERSION` | `1.0.1` | `prompts.py` line 5 |

> [!NOTE]
> The `.env.example` suggests `gemini-3.8-flash` as the default model, but the actual code default in `gemini_analyzer.py` is `gemini-3.5-flash-lite`. The user's `.env` currently uses `gemini-3.5-flash-lite`. These should be aligned.

---

## 7. Ground Truth vs VLM Predictions

| Aspect | Ground Truth (Simulated) | VLM Predictions (Gemini) |
|---|---|---|
| Source | Hand-authored JSON scenario | Gemini Vision API analysis of real images |
| Identity | Persistent `track_id` (e.g. `person_01`) | Frame-scoped `det_1`, `det_2` (no tracking) |
| Timestamps | Precise ISO 8601 with timezone | `captured_at` from manifest (currently all null) |
| GPS | Exact coordinates from scenario | From manifest (currently all null) |
| Zone | Explicitly labelled | From manifest (currently all null) |
| Confidence | Set to 1.0 (ground truth) | Model's self-reported estimate (0.0–1.0) |
| Tables | `frames`, `observations` | `vlm_frame_analyses`, `vlm_detections` |
| Rules operate on? | ✅ Yes | ❌ Not yet |

---

## 8. Setup and Execution Commands (Windows PowerShell)

### Initial Setup

```powershell
# Clone repository
git clone <repository-url>
cd drone-security-analyst

# Create virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Configure API key
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY=<your-key>
```

### Run Simulated Pipeline

```powershell
.venv\Scripts\python.exe -m app.main
```

Expected output:
```
Simulated scenario ingested. No vision model and no live drone were used.
mission_id: MISSION-001
source: simulated_ground_truth
frames_ingested: 12
observations_stored: 10
alerts: 1
loitering: track_id=person_01 zone=main_gate start=2026-11-06T00:00:00+05:30 end=2026-11-06T00:01:30+05:30 duration_seconds=90 frames=FRAME-001,FRAME-002,FRAME-003,FRAME-004
vehicle_entries: track_id=vehicle_01 count=2 frames=FRAME-005,FRAME-009
```

### Run VLM Analysis

```powershell
# Dry run (no API calls, no DB writes)
.venv\Scripts\python.exe scripts/analyze_images.py --dry-run

# Analyse one image (safety default)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1

# Force re-analysis with current prompt version
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1 --force

# Analyse from directory instead of manifest
.venv\Scripts\python.exe scripts/analyze_images.py --directory data/frames --limit 1

# Analyse all images (requires explicit confirmation)
.venv\Scripts\python.exe scripts/analyze_images.py --all --confirm-all
```

### Run Tests

```powershell
# All 37 tests (zero API calls)
.venv\Scripts\python.exe -m unittest discover -s tests -v

# Individual test files
.venv\Scripts\python.exe -m unittest tests/test_pipeline.py -v
.venv\Scripts\python.exe -m unittest tests/test_repository.py -v
.venv\Scripts\python.exe -m unittest tests/test_vision.py -v
.venv\Scripts\python.exe -m unittest tests/test_vlm_ingestion.py -v
```

### Inspect Database

```powershell
.venv\Scripts\python.exe scripts/verify_database.py
```

---

## 9. Test Results (Verified 2026-11-06T10:15+05:30)

**48 tests, 0 failures, 0 errors.**

| Test File | Tests | Description |
|---|---|---|
| `test_context.py` | 11 | ContextManager: person_01 (4 obs, standing/walking), vehicle_01 (entering/inside/exiting/re-entry), person_02 warehouse, cross-mission track_id isolation, activity changes, zone changes, >45s gaps, empty frame safety, invalid timestamps, out-of-order rejection, SQLite restart rebuild, VLM detection rejection |
| `test_pipeline.py` | 5 | End-to-end: idempotency, loitering episodes, broken episodes, walking suppression, separate tracks |
| `test_repository.py` | 4 | Repository: mission loading, search/history, separate alerts, idempotency |
| `test_vision.py` | 8 | Vision module: schema validation, mocked analysis, empty detections, missing files, bad format, malformed output, caching, missing API key |
| `test_vlm_ingestion.py` | 20 | VLM pipeline: persistence, multiple detections, empty detections, cache hit, force reprocess, failure retry, manifest validation, ground-truth isolation, conservative activity (5 tests), prompt version cache invalidation (2 tests), CLI arguments (4 tests), cache-hit reporting (1 test) |

All tests run completely offline with mocked Gemini responses where appropriate. Zero billable API calls.

---

## 10. Git Status (Verified 2026-11-06)

**Two commits exist:**
```
41c29c7 Complete drone security ingestion and indexing foundation
628a739 WIP: checkpoint drone security pipeline
```

**Uncommitted changes (staged and untracked):**
- Modified: `.env.example`, `README.md`, `app/database.py`, `app/repository.py`, `docs/architecture.md`, `requirements.txt`
- New (untracked): `app/perception/`, `data/frames/`, `scripts/analyze_images.py`, `scripts/test_gemini_vision.py`, `tests/test_vision.py`, `tests/test_vlm_ingestion.py`

> [!WARNING]
> The entire VLM perception layer, CLI, and associated tests are **uncommitted**. A commit should be made before further development.

---

## 11. Known Issues and Limitations

1. **No cross-frame object tracking for VLM detections.** Each image gets independent `det_1`, `det_2` IDs. There is no mechanism to recognise the same vehicle across two images.

2. **Image manifest metadata is all null.** All 6 images have `mission_id`, `frame_id`, `captured_at`, `zone`, `latitude`, `longitude`, and `altitude_m` set to `null`. VLM detections cannot be queried by zone, time, or location.

3. **Model default mismatch.** Code default is `gemini-3.5-flash-lite`, `.env.example` suggests `gemini-3.8-flash`.

4. **Legacy detection IDs in database.** The 5 detections from prompt v1.0.0 use bare `det_1`..`det_5` as primary keys (before the namespacing fix). New detections use `{analysis_id}:det_{N}`. Both formats coexist safely but are inconsistent.

5. **Only 1 of 6 images has been analysed.** `car_entering_gate.png` has been processed. The other 5 images have not been sent to Gemini.

6. **Security rules do not operate on VLM detections.** Loitering detection and vehicle entry counting only work on the ground-truth `observations` table.

7. **No LangGraph agent.** Historical question-answering is not implemented.

8. **No context management module.** Cross-frame VLM detection correlation is not implemented.

9. **Uncommitted work.** All VLM-related code is untracked in Git.

10. **`.env.example` model mismatch.** Shows `gemini-3.8-flash` but the code default and user's actual `.env` use `gemini-3.5-flash-lite`.

---

## 12. Remaining Project Requirements

### Required for Submission

| Task | Priority | Depends On |
|---|---|---|
| Process remaining 5 images through VLM | High | API key configured |
| Context Management module | High | VLM detections populated |
| LangGraph Analyst Agent | High | Context Management |
| Historical query interface | High | LangGraph Agent |
| PDF report | Medium | All features implemented |
| Narrated demo video | Medium | All features implemented |
| AI-assistance documentation | Medium | Submission |
| Git commit of VLM layer | High | Immediate |

### Ordered Next Steps

#### A. Context Management (Next Task)

Design and implement a module that:
- Correlates VLM detections across multiple frames (e.g., "white vehicle near gate" appearing in two images).
- Maintains object context without fabricating persistent `track_id` values.
- Provides evidence chains linking observations to specific frame analyses.
- Consider temporal correlation if timestamps become available in the manifest.

#### B. LangGraph Analyst Agent

Design and implement a conversational agent that:
- Reads the SQLite database (both ground-truth and VLM layers).
- Answers historical questions like "What vehicles were seen near the gate?"
- Grounds answers in stored evidence (frame IDs, visual_evidence text, captions).
- Uses LangGraph for state management, tool routing, and conversation flow.
- Does NOT make security determinations — those remain in deterministic rules.

#### C. Integration and Documentation

- Connect VLM detections to the security rules engine (if cross-frame tracking is implemented).
- Generate mission summaries combining ground-truth and VLM data.
- Write the final PDF report.
- Record the narrated demo video.
- Commit all work with clear Git messages.

---

## 13. Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Yes (for VLM) | Google AI Studio API key. Never commit. |
| `GEMINI_MODEL` | No | Gemini model identifier. Default: `gemini-3.5-flash-lite` in code. |

---

## 14. Security and Reliability Considerations

- **API key protection:** `.env` is git-ignored. Key is loaded via `python-dotenv` at runtime. Analyzer raises `ValueError` immediately if key is empty.
- **No credentials in logs:** Error messages strip the key. Logger never prints it.
- **Path traversal guard:** `load_and_validate_manifest()` rejects relative paths that resolve outside the project root.
- **Idempotent writes:** All insert functions check for existing rows before writing. Same data inserted twice is a no-op.
- **Atomic VLM inserts:** `insert_vlm_analysis()` uses a single `connection_scope()` transaction. Detections are written in the same transaction as the analysis.
- **Safe CLI defaults:** `--limit 1` by default. `--all` requires `--confirm-all`. `--dry-run` available.
- **No automatic bulk processing.** Every VLM API call requires explicit CLI invocation.
- **Foreign key enforcement:** Every `connect()` call enables `PRAGMA foreign_keys = ON` and verifies it.

