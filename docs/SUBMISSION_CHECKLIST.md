# FlytBase AI Engineer Assignment — Final Submission Checklist

**Candidate:** [Candidate Name]  
**Position:** AI Engineer — Autonomous Drone Surveillance  
**Repository:** Private GitHub Repository  
**Submission Target:** `assignments@flytbase.com`  
**Date of Completion:** November 2026  

---

## 1. Repository Cleanliness & Security Hygiene

- [ ] **No Secrets or Credentials Committed:**
  - Verify `.env` is listed in `.gitignore` and **not** tracked by Git (`git status --ignored`).
  - Confirm `GEMINI_API_KEY` or any other personal tokens are not present in any committed source code, config files, or markdown documentation.
  - Verify dummy/mock API keys are used in all test files (e.g., `tests/test_agent.py` uses `GEMINI_API_KEY=mock-key` or mocked responses).
- [ ] **No Build Artifacts or Temporary Caches Committed:**
  - `__pycache__/` and `*.pyc` files removed and ignored.
  - Test/temporary SQLite databases removed (only standard initial seed/test fixtures or `data/drone_security.db` tracked as intended).
  - Benchmark run temporary directories (`data/benchmark/` output is reproducible via script).
- [ ] **Clean Working Tree:**
  - Run `git status` to ensure all necessary documentation and scripts are staged and committed with clean, professional commit messages.

---

## 2. GitHub Private Repository Setup

- [ ] **Repository Visibility:**
  - The repository **MUST BE PRIVATE** (as per assignment security instructions).
- [ ] **Collaborator Access for FlytBase Evaluators:**
  - Navigate to **GitHub Repository Settings** &rarr; **Collaborators**.
  - Click **Add people**.
  - Enter `assignments@flytbase.com` and send the collaboration invitation.
  - Confirm the pending invitation status is visible in GitHub Settings.

---

## 3. Documentation Verification

Verify that all required documentation deliverables are present, accurate, and aligned with actual implementation:

| Deliverable | Path | Status | Verification Criteria |
| :--- | :--- | :---: | :--- |
| **Project README** | [`README.md`](file:///D:/ml/drone-security-analyst/README.md) | [ ] | Includes architecture summary, setup instructions, CLI usage, test execution, benchmark commands, and AI tools disclosure. |
| **Feature Specification** | [`docs/FEATURE_SPECIFICATION.md`](file:///D:/ml/drone-security-analyst/docs/FEATURE_SPECIFICATION.md) | [ ] | Covers FR-1 (Video & Perception), FR-2 (Frame Indexing & Context), FR-3 (Agentic Security Analyst & Actions). |
| **System Architecture** | [`docs/ARCHITECTURE.md`](file:///D:/ml/drone-security-analyst/docs/ARCHITECTURE.md) | [ ] | Contains 3 Mermaid diagrams: high-level data pipeline, LangGraph state machine, and SQLite indexing/retrieval hierarchy. |
| **Testing Guide & Matrix** | [`docs/TESTING.md`](file:///D:/ml/drone-security-analyst/docs/TESTING.md) | [ ] | Comprehensive 23-test case master table with mocked vs. live indicators, execution instructions, and scenario coverage. |
| **Scalability Benchmark** | [`docs/SCALABILITY_BENCHMARK.md`](file:///D:/ml/drone-security-analyst/docs/SCALABILITY_BENCHMARK.md) | [ ] | Methodologies, compound indexing analysis (`idx_frames_mission_timestamp`, `idx_frames_zone_timestamp`, `idx_observations_frame`), and scaling results (100, 1k, 5k frames). |
| **Final Validation Report** | [`docs/FINAL_VALIDATION_REPORT.md`](file:///D:/ml/drone-security-analyst/docs/FINAL_VALIDATION_REPORT.md) | [ ] | Functional requirement audit, regression test suite summary (104 tests), and production gap remediation records. |
| **Technical Assignment Report** | [`reports/Drone_Security_Analyst_Technical_Report.pdf`](file:///D:/ml/drone-security-analyst/reports/Drone_Security_Analyst_Technical_Report.pdf) | [ ] | 17-page publication-grade PDF report compiled via headless Edge engine with executive summary, benchmark figures, and citations. |

---

## 4. Test Suite Execution & Reproducibility

- [ ] **Unit & Integration Test Suite:**
  - Execute:
    ```bash
    .venv\Scripts\python.exe -m unittest discover -s tests
    ```
  - Confirm: **104 tests pass** with `0 failures`, `0 errors`, in ~7.5 seconds.
- [ ] **Scalability Benchmark Script:**
  - Execute:
    ```bash
    .venv\Scripts\python.exe scripts/benchmark_scalability.py
    ```
  - Confirm: Generates `scalability_results.json` and `scalability_results.csv` with all 9 assertion checks passing (`all_ok = True`).
- [ ] **Interactive CLI Agent:**
  - Execute dry-run or single-query mode to verify conversational statefulness and citation guardrails:
    ```bash
    .venv\Scripts\python.exe scripts/run_agent.py --mission-id MISSION-001 --question "What security incidents occurred during this mission?"
    ```
  - Confirm: Agent queries context and frame indices, outputs deterministic findings, evidence citations (`[frame_id: ...]`), and security recommendations.

---

## 5. Demonstration Videos Verification

Prepare and record the three demonstration videos as specified in `docs/demo/`:

- [ ] **Video 1: Video Ingestion, Telemetry & Security Monitoring (3–5 min)**
  - Script: [`docs/demo/VIDEO_1_VIDEO_PROCESSING_SCRIPT.md`](file:///D:/ml/drone-security-analyst/docs/demo/VIDEO_1_VIDEO_PROCESSING_SCRIPT.md)
  - Content: Input video inspection, telemetry extraction, VLM perception pipeline, rule-based security alert triggering (`loitering`, `unauthorized_vehicle`), and SQLite database persistence.
  - Recording Check: Audio clear, terminal legible, timing between 3 and 5 minutes.
- [ ] **Video 2: Agentic Security Analyst & Conversational Reasoning (4–6 min)**
  - Script: [`docs/demo/VIDEO_2_AI_ANALYST_SCRIPT.md`](file:///D:/ml/drone-security-analyst/docs/demo/VIDEO_2_AI_ANALYST_SCRIPT.md)
  - Content: LangGraph cyclic state graph, multi-turn conversational session (`thread_id`), cross-mission evidence grounding (`[frame_id: ...]`), and structured security recommendations.
  - Recording Check: Terminal font enlarged, tool call outputs highlighted, timing between 4 and 6 minutes.
- [ ] **Video 3: Scalability Benchmark & Frame Retrieval Performance (3–4 min)**
  - Script: [`docs/demo/VIDEO_3_SCALABILITY_SCRIPT.md`](file:///D:/ml/drone-security-analyst/docs/demo/VIDEO_3_SCALABILITY_SCRIPT.md)
  - Content: Compound SQLite index architecture (`idx_frames_mission_timestamp`, `idx_frames_zone_timestamp`, `idx_observations_frame`), live benchmark run across 100, 1k, and 5k frames, sub-millisecond retrieval verification, and automated correctness checks.
  - Recording Check: JSON metrics explained, isolation verified (production DB untouched), timing between 3 and 4 minutes.
- [ ] **Hosting & Permissions:**
  - Upload videos to Google Drive, Loom, or YouTube (Unlisted).
  - Verify share permissions are set to **"Anyone with the link can view"** (test in an Incognito/Private browser window).

---

## 6. Final Submission Package Assembly

- [ ] Fill in all placeholders in [`docs/demo/SUBMISSION_EMAIL.md`](file:///D:/ml/drone-security-analyst/docs/demo/SUBMISSION_EMAIL.md):
  - `[Candidate Name]`
  - `[Contact Phone / Email]`
  - `[GitHub Repository Link]`
  - `[Google Drive / Video Link 1]`
  - `[Google Drive / Video Link 2]`
  - `[Google Drive / Video Link 3]`
  - `[PDF Report Link]` (or attach `reports/Drone_Security_Analyst_Technical_Report.pdf` directly to the email)
- [ ] Send submission email to `assignments@flytbase.com` before the deadline.
- [ ] Verify receipt / delivery of email.

