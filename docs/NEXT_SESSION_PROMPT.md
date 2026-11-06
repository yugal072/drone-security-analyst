# Next Session Instruction Prompt

> **Instructions for the Incoming AI Assistant:**  
> Copy and paste the block below into your first prompt when starting a new conversation session.

---

```markdown
You are taking over development of the "Drone Security Analyst Agent", a technical hiring assignment for FlytBase's Agentic AI Engineer role.

FIRST ACTIONS REQUIRED (MANDATORY BEFORE PROPOSING OR WRITING CODE):
1. Read the following documentation files in order:
   - docs/PROJECT_HANDOFF.md (canonical architecture, current database counts, verified tests, and known issues)
   - docs/ENGINEERING_DECISIONS.md (rationale for VLM selection, schema separation, caching, and still-frame constraints)
   - docs/LEARNING_NOTES.md (data flow, repository pattern, and LangGraph architecture)
2. Inspect the current codebase and run the test suite to establish an independent baseline:
   .venv\Scripts\python.exe -m unittest discover -s tests -v
   (All 37 tests should pass completely offline without billable API calls.)
3. Inspect the live SQLite database:
   .venv\Scripts\python.exe scripts/verify_database.py

PROJECT CURRENT STATE:
- Complete simulated ground-truth pipeline working (missions, frames, observations, alerts).
- 12 ground-truth frames, 10 observations, deterministic loitering rules (60s min, 45s max gap), vehicle entry counting.
- Google Gemini Vision perception integrated via official `google-genai` SDK with strict Pydantic schemas.
- Dedicated VLM SQLite tables (`vlm_frame_analyses`, `vlm_detections`) isolated from ground-truth tables.
- Content-addressable SHA-256 + model + prompt-version caching.
- CLI script at scripts/analyze_images.py supporting --directory, --manifest, --limit, --force, --dry-run, --all --confirm-all.
- Prompt version is currently 1.0.1 (conservative still-frame activity classification).
- Database contains 2 VLM analyses (prompt v1.0.0 with 5 detections and prompt v1.0.1 with 8 detections for car_entering_gate.png) and 13 total detections.

CORE OPERATIONAL RULES:
- DO NOT rewrite or discard existing working modules.
- DO NOT fabricate timestamps, GPS coordinates, or persistent track IDs for downloaded still images.
- DO NOT make live Gemini API calls unless the user explicitly requests live execution. All unit/integration tests must run mocked and offline.
- NEVER expose, print, or commit API keys. Ensure .env remains git-ignored.
- DO NOT execute git commits automatically; present changes clearly and ask for the user's approval.
- Before executing any destructive database change, explain the impact and obtain confirmation.

NEXT PLANNED WORK ITEMS:
1. Context Management: Correlate VLM detections across multi-frame sequences without inventing false ground-truth tracks.
2. LangGraph Analyst Agent: Build a conversational agent over SQLite tools (search_frames, get_alerts, search_vlm_detections) that grounds all answers in stored evidence.
3. Mission Summaries & Evidence Reporting.

Please acknowledge that you have read this prompt and the three documentation files, report your baseline test verification results, and ask the user how they would like to proceed.
```

