# Runbook and Debugging Guide

This runbook provides step-by-step Windows PowerShell instructions for setting up, operating, testing, and troubleshooting the Drone Security Analyst prototype.

---

## 1. Environment Setup

### Prerequisites
- Windows 10/11 with PowerShell 5.1+ or PowerShell 7+
- Python 3.11 or Python 3.12 installed and added to `PATH`
- Google Gemini API key (from Google AI Studio)

### Step 1: Create and Activate Virtual Environment
```powershell
# Navigate to project root
cd D:\ml\drone-security-analyst

# Create virtual environment
python -m venv .venv

# Activate virtual environment
.venv\Scripts\Activate.ps1
```
*(If PowerShell restricts script execution, run: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`)*

### Step 2: Install Dependencies
```powershell
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Step 3: Configure Environment Variables
Copy the example environment file and configure your API key:
```powershell
Copy-Item .env.example .env
```
Edit `.env` and set:
```ini
GEMINI_API_KEY=your_actual_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_AGENT_MODEL=gemini-3.5-flash-lite
```
> [!CAUTION]
> Never commit your `.env` file to version control. It is ignored by `.gitignore`.

---

## 2. Standard Operational Workflows

### Workflow 1: Run Simulated Surveillance Pipeline
Ingests the demo mission JSON scenario, checks data validity, writes frames and observations to SQLite, and executes deterministic security rules (loitering and vehicle entries).

```powershell
.venv\Scripts\python.exe -m app.main
```
**Expected Output:**
```text
Simulated scenario ingested. No vision model and no live drone were used.
mission_id: MISSION-001
source: simulated_ground_truth
frames_ingested: 12
observations_stored: 10
alerts: 1
loitering: track_id=person_01 zone=main_gate start=2026-11-06T00:00:00+05:30 end=2026-11-06T00:01:00+05:30 duration_seconds=60 frames=FRAME-001,FRAME-002,FRAME-003
vehicle_entries: track_id=vehicle_01 count=2 frames=FRAME-005,FRAME-009
```

### Workflow 2: Inspect Reconstructed Context
Inspects how [`ContextManager`](../app/context/manager.py#L33) reconstructs tracks, observation episodes, and temporal duration from stored SQLite observations:

```powershell
.venv\Scripts\python.exe scripts/show_mission_context.py
```

### Workflow 3: Preview Image Perception (Dry Run)
Validates image files and manifest without calling Gemini or spending quota:
```powershell
.venv\Scripts\python.exe scripts/analyze_images.py --dry-run
```

### Workflow 4: Analyze Images with Gemini Vision
Processes images through the multimodal perception pipeline:
```powershell
# Analyze 1 image (safest default)
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1

# Force re-analysis of cached image
.venv\Scripts\python.exe scripts/analyze_images.py --limit 1 --force

# Process all discovered images (requires explicit confirmation)
.venv\Scripts\python.exe scripts/analyze_images.py --all --confirm-all
```

### Workflow 5: Run the Conversational Analyst Agent
Query historical records using the LangGraph AI analyst:

```powershell
# One-shot historical query
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --question "Were there any loitering incidents?"

# Query VLM perception records
.venv\Scripts\python.exe scripts/run_agent.py --question "What vehicles did Gemini detect in car_entering_gate.png?"

# Interactive multi-turn chat session with memory
.venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --thread-id session-operator-01 --interactive
```

---

## 3. Running Automated Tests

Run the full offline test suite (72 tests, ~5–6 seconds):
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Run specific test modules:
```powershell
# Test LangGraph agent and regression fixes
.venv\Scripts\python.exe -m unittest tests/test_agent.py -v

# Test ContextManager and episode reconstruction
.venv\Scripts\python.exe -m unittest tests/test_context.py -v

# Test VLM ingestion and caching
.venv\Scripts\python.exe -m unittest tests/test_vlm_ingestion.py -v
```

---

## 4. Troubleshooting & Common Failures

### 1. `PermissionError: [WinError 32] The process cannot access the file because it is being used by another process`
- **Cause:** On Windows, an unclosed SQLite connection or process lock prevents file deletion during test cleanup or script runs.
- **Fix:** In Python, ensure database connections and `SqliteSaver` checkpointers are explicitly closed before cleaning up directories. In PowerShell, close open Python processes:
  ```powershell
  Get-Process -Name python -ErrorAction SilentlyContinue | Stop-Process -Force
  ```

### 2. `UNIQUE constraint failed: vlm_detections.detection_id`
- **Cause:** Legacy code inserted bare detection IDs (e.g. `det_1`). When a second image was analyzed, `det_1` collided with the previous row.
- **Fix:** Verified in [`app/repository.py#L437`](../app/repository.py#L437): all detection IDs are now composite-prefixed with the analysis ID (e.g. `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1`).

### 3. `ValueError: GEMINI_API_KEY is not configured`
- **Cause:** The `.env` file does not exist, or `GEMINI_API_KEY` is empty or set to the placeholder string.
- **Fix:** Ensure `.env` is present in the project root and contains a valid API key without quotes:
  ```ini
  GEMINI_API_KEY=AIzaSy...
  ```

### 4. `API rate limit error` (HTTP 429) or `Service Unavailable` (HTTP 503)
- **Cause:** Google Gemini API quota limits or temporary server unavailability.
- **Behavior:** The ingestion script ([`app/perception/ingestion.py`](../app/perception/ingestion.py)) features automatic exponential backoff retry. If all retries fail, it records `status="failed"` in `vlm_frame_analyses` without corrupting previously stored records.
- **Fix:** Wait 60 seconds and rerun with `--force` or `--limit 1`.

### 5. `Deterministic Grounding Audit` Warning in Agent Output
- **Example Warning:**
  ```markdown
  > [!WARNING]
  > Deterministic Grounding Audit: The following cited identifier(s) were NOT verified in the tool retrieval registry: FRAME-999.
  ```
- **Cause:** The model mentioned an identifier in its response that was **not** present in the `evidence_provenance` of any tool executed during that turn.
- **Fix:** This is working as intended—the safety guard is catching a hallucination! Check the conversation thread to see if the user's prompt suggested a fake identifier.

---

## 5. Inspecting Database Records Directly

You can inspect the SQLite databases directly using PowerShell:

```powershell
# Inspect table counts in the surveillance evidence database
.venv\Scripts\python.exe -c "
import sqlite3
conn = sqlite3.connect('data/drone_security.db')
cur = conn.cursor()
for table in ['missions', 'frames', 'observations', 'alerts', 'vlm_frame_analyses', 'vlm_detections']:
    cur.execute(f'SELECT count(*) FROM {table}')
    print(f'{table:22}: {cur.fetchone()[0]} rows')
"
```

```powershell
# Inspect active conversation threads in the checkpointer database
.venv\Scripts\python.exe -c "
import sqlite3
conn = sqlite3.connect('data/agent_checkpoints.sqlite')
cur = conn.cursor()
cur.execute('SELECT DISTINCT thread_id FROM checkpoints')
print('Active Threads:', [r[0] for r in cur.fetchall()])
"
```

---

## Related Documentation

- [Testing and Validation](./TESTING_AND_VALIDATION.md) — Offline test suite details and regression verification.
- [Tools and Data Sources](./TOOLS_AND_DATA_SOURCES.md) — Reference for read-only database tools.
- [Next Steps and Technical Debt](./NEXT_STEPS_AND_TECHNICAL_DEBT.md) — Known architectural limitations and recommended roadmap.

