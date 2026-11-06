# Drone Security Analyst Agent

Prototype for processing simulated drone surveillance video frames, indexing telemetry and observations in SQLite, detecting security events, and analyzing real drone frames using Google's Gemini Vision API.

---

## 1. Quick Start

### Prerequisites
- Python 3.11+
- A Google Gemini API key configured in `.env` (optional for simulated tests)

### Environment Setup
```powershell
# Copy environment configuration
cp .env.example .env

# Install dependencies
pip install -r requirements.txt
```

---

## 2. Running Verification and Tests

All tests run completely offline and make zero billable API calls:

```powershell
# Run full test suite (25 unit and integration tests)
.venv\Scripts\python.exe -m unittest discover -s tests -v

# Run database verification script
.venv\Scripts\python.exe scripts/verify_database.py
```

---

## 3. Running the Pipelines

### A. Simulated Ground-Truth Mission Pipeline
Processes the 12-frame benchmark simulation (`data/scenarios/demo_mission.json`), indexes observations, and detects loitering:
```powershell
.venv\Scripts\python.exe -m app.main
```

### B. Gemini Vision Frame Ingestion Pipeline
Analyzes real drone frames from `data/frames/` using Gemini Vision and stores structured visual observations in dedicated SQLite tables:

```powershell
# 1. Dry run (inspect manifest and cache without calling Gemini or modifying database)
.venv\Scripts\python.exe scripts/analyze_images.py --dry-run

# 2. Analyze one image (default safety limit = 1)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1

# 3. Analyze all images (requires explicit confirmation)
.venv\Scripts\python.exe scripts/analyze_images.py --all --confirm-all

# 4. Force re-analysis (bypasses database cache)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1 --force
```

---

## 4. Database Architecture

SQLite database (`data/drone_security.db`) contains two isolated data layers:

1. **Simulated Ground-Truth Layer:**
   - `missions`, `frames`, `observations`, `alerts`
   - Strict `NOT NULL` constraints on timestamps and GPS coordinates.
   - Deterministic rule testing benchmark.

2. **VLM Perception Layer:**
   - `vlm_frame_analyses`: Captions, model metadata, latency, and SHA-256 file hashes.
   - `vlm_detections`: Image-scoped object detections (`object_type`, `color`, `activity`, `confidence`, `visual_evidence`).
   - Deduplication by `(image_hash, model_name, prompt_version)`.

