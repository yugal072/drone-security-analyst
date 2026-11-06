# Beginner-Friendly Learning Notes & Concept Guide

> **Document Status:** Reference Guide  
> **Target Audience:** Project Owner & Engineers mastering Agentic AI and Surveillance Systems  
> **Source References:** Mapped directly to codebase implementations in `drone-security-analyst`

---

## 1. Python Ingestion Pipeline

### Concept
An **ingestion pipeline** is an automated workflow that takes raw external data (JSON scenarios, sensor logs, or images), validates that it conforms to domain constraints, and persists it into structured storage.

### How It Works in This Project
* **File:** [`app/ingestion.py`](file:///d:/ml/drone-security-analyst/app/ingestion.py)
* **Functions:** `load_scenario(path)` $\rightarrow$ `validate_scenario(data)` $\rightarrow$ `ingest_mission(data, db_path)`
* **Key Mechanism:** 
  1. *Validation Before Writing:* `validate_scenario` checks all required keys (`mission_id`, `drone_id`, `timestamp`, `observations`) and guarantees chronological ordering of frames before making any database calls.
  2. *Fail-Fast Principle:* If frame 11 has an invalid timestamp, the pipeline aborts immediately; zero rows are written to SQLite, preventing partial or corrupt states.

---

## 2. SQLite and the Repository Pattern

### Concept
The **Repository Pattern** decouples data access logic from business logic. Application code (e.g., security rules or API endpoints) does not execute raw SQL queries directly; instead, it calls semantic functions like `insert_frame()`, `get_object_history()`, or `search_vlm_detections()`.

### How It Works in This Project
* **Files:** [`app/database.py`](file:///d:/ml/drone-security-analyst/app/database.py), [`app/repository.py`](file:///d:/ml/drone-security-analyst/app/repository.py)
* **Key Mechanisms:**
  1. *Strict Foreign Key Enforcement:* In SQLite, foreign keys are disabled by default. In `app/database.py`:
     ```python
     connection.execute("PRAGMA foreign_keys = ON")
     ```
     This ensures an observation cannot reference a non-existent `frame_id`.
  2. *Context Management & Atomicity:* `connection_scope(db_path)` wraps operations in a transaction context manager that automatically issues `COMMIT` on success or `ROLLBACK` on any raised exception.
  3. *Idempotent Inserts:* Functions like `insert_mission` and `insert_frame` check for prior existence before inserting. Re-running the pipeline with the same scenario inserts 0 duplicate rows.

---

## 3. Vision-Language Models (VLMs) & Structured Output

### Concept
A **Vision-Language Model (VLM)** processes both pixels and textual tokens simultaneously. Without schema enforcement, VLMs return arbitrary markdown text that is hard for code to parse reliably. **Structured Output** forces the model's token sampler to strictly adhere to a JSON schema derived from Pydantic classes.

### How It Works in This Project
* **Files:** [`app/perception/schemas.py`](file:///d:/ml/drone-security-analyst/app/perception/schemas.py), [`app/perception/gemini_analyzer.py`](file:///d:/ml/drone-security-analyst/app/perception/gemini_analyzer.py)
* **Key Mechanisms:**
  1. *Pydantic Model Definition:*
     ```python
     class Detection(BaseModel):
         object_type: ObjectType       # Enum: person, vehicle, etc.
         color: str | None             # Discernible color or null
         activity: ObjectActivity     # Enum: standing, walking, unknown, etc.
         confidence: float             # Constrained between 0.0 and 1.0
         visual_evidence: str          # Grounded visual explanation
     ```
  2. *Gemini API Binding:* The analyzer passes `response_schema=RawFrameAnalysis` and `response_mime_type="application/json"` to `client.models.generate_content(...)`. The Gemini API guarantees that the returned JSON strictly matches the Pydantic schema structure.

---

## 4. Image Hashing & Caching

### Concept
Vision API calls consume network bandwidth, token quotas, and money. **Content-addressable caching** computes a cryptographic digest of an image's raw bytes (SHA-256) and stores it with the model name and prompt version. If the exact same image is evaluated under the same configuration, the system returns the cached result without calling the API.

### How It Works in This Project
* **Files:** [`app/perception/ingestion.py`](file:///d:/ml/drone-security-analyst/app/perception/ingestion.py), [`app/database.py`](file:///d:/ml/drone-security-analyst/app/database.py)
* **Key Mechanisms:**
  1. `compute_image_hash(image_path)` reads chunks of 64 KB and generates a hex digest.
  2. Cache key lookup:
     ```python
     cached = get_vlm_analysis_by_hash(img_hash, model_name, prompt_version, db_path)
     ```
  3. Invalidation: Changing `PROMPT_VERSION` in `prompts.py` (e.g. from `1.0.0` to `1.0.1`) changes the query parameters, automatically causing a cache miss without corrupting existing database history.

---

## 5. Object Detection vs. Object Tracking

### Concept
* **Object Detection:** Identifies *what* is in an individual image at an instant in time. Output: "There is a person at coordinates $(x,y)$ with confidence 0.95."
* **Object Tracking:** Establishes *temporal continuity* across sequential frames. Output: "The person in Frame 1 is the same entity (`track_id='person_01'`) as the person in Frame 2."

### How It Works in This Project
* *Simulated Data:* Hand-authored ground truth provides persistent `track_id` values across frames (e.g., `person_01` standing in frames 1–4).
* *VLM Perception:* Analyzes individual still images independently. It assigns image-scoped IDs (`det_1`, `det_2`) and explicitly **does not** invent `track_id` values. Linking detections across time requires downstream data association (e.g., Kalman filtering, spatial proximity, or an agent context manager).

---

## 6. Context Management vs. Conversational Memory

### Concept
* **Conversational Memory:** Remembers user chat history ("User asked about cars, then asked 'what color were they?'").
* **Surveillance Context Management:** Maintains a stateful understanding of physical assets and tracks over time ("Vehicle A entered at 02:00, was last seen at Zone B at 02:05, and has been stationary for 120 seconds").

### In This Architecture
* In the upcoming LangGraph Analyst Agent, **Context Management** will query the historical database to aggregate trajectories and alert evidence, while **Conversational Memory** will manage user dialogue history across chat turns.

---

## 7. LangGraph Fundamentals (Planned Architecture)

### Concept
[LangGraph](https://github.com/langchain-ai/langgraph) is an orchestration framework for building stateful, multi-actor agent workflows using graph data structures.

### Key Concepts
1. **State (`TypedDict` / Pydantic):** The shared memory object passed between nodes (e.g., user query, retrieved database records, evidence list, final answer).
2. **Nodes:** Python functions that take the current State, execute an action (e.g., query SQLite, filter frames, invoke an LLM), and return updated State fields.
3. **Edges (Conditional & Direct):** Direct edges route unconditionally (`A -> B`). Conditional edges inspect State to decide which node to visit next (e.g., if database returned 0 records $\rightarrow$ broaden search; else $\rightarrow$ synthesize answer).
4. **Tools:** Distinct callable functions exposed to the model (e.g., `search_frames_by_time`, `get_loitering_alerts`, `search_vlm_detections`).
5. **Checkpointers:** Persistence mechanisms that save graph state at every step, enabling multi-turn conversation and human-in-the-loop review.

---

## 8. Complete End-to-End Data Flow

```
[Simulated Scenario: demo_mission.json]
         │
         ▼
[app/ingestion.py: validate_scenario]
         │
         ▼
[app/repository.py: insert_mission / insert_frame / insert_observation]
         │
         ▼
[SQLite: missions, frames, observations]
         │
         ▼
[app/rules.py: detect_loitering / count_vehicle_entries]
         │
         ▼
[SQLite: alerts]

─────────────────────────────────────────────────────────────────────────

[Real Image Files: data/frames/*.png]
         │
         ▼
[manifest.json: metadata & file paths]
         │
         ▼
[scripts/analyze_images.py & app/perception/ingestion.py]
         │
         ├── Check SQLite cache (image_hash, model_name, prompt_version)
         │       └── Cache hit ──► Return stored results
         │
         └── Cache miss ──► [app/perception/gemini_analyzer.py]
                                   │
                                   ▼ (Calls Google Gemini API)
                            Structured RawFrameAnalysis JSON
                                   │
                                   ▼
                            [app/repository.py: insert_vlm_analysis]
                                   │
                                   ▼
                            [SQLite: vlm_frame_analyses, vlm_detections]
```

