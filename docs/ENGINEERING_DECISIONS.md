# Engineering Decisions & Architectural Records

> **Document Status:** Canonical Record  
> **Project:** Drone Security Analyst Agent (FlytBase Technical Hiring Assignment)  
> **Purpose:** Document rationale, trade-offs, discarded alternatives, and defenses for every key technical choice to ensure interview-level defendability.

---

## 1. Vision-Language Model Selection (Google Gemini Vision)

### Decision
Use Google's **Gemini Vision** via the official `google-genai` SDK (`gemini-3.5-flash-lite` configured in active `.env`, `gemini-3.8-flash` supported).

### Why Gemini?
1. **Native Multimodal Architecture:** Gemini models process image tokens natively in context rather than relying on a separate vision encoder projecting into text embedding space via linear projection layers.
2. **First-Class Structured Output (`response_schema`):** Gemini provides native enforcement of JSON Schema via Pydantic model definitions directly on API request parameters (`response_mime_type="application/json"`, `response_schema=RawFrameAnalysis`). This guarantees schema-adherent parsing without brittle post-hoc regex extraction.
3. **Latency & Cost Efficiency:** `gemini-3.5-flash-lite` / `gemini-3.8-flash` provide fast inference turnaround (typically < 1.5–4.0s for high-resolution 1080p security frames) at low token rates, ideal for video-frame batching.
4. **Modern Official SDK:** Using `google-genai` (SDK version `>=2.34.0`) adheres to Google's current API guidelines, avoiding deprecated `google-generativeai` interfaces.

### Alternatives Considered & Rejected
* **Local Vision Models (e.g., YOLOv8 / Florence-2 / Qwen2-VL local):**
  * *Trade-off:* High setup complexity, requires dedicated local CUDA hardware/VRAM, heavyweight dependencies (Torch, torchvision), and lacks natural-language contextual captioning out of the box.
* **OpenAI GPT-4o / GPT-4o-mini:**
  * *Trade-off:* Strong vision capabilities, but Gemini was selected as per platform guidance and native integration, offering generous developer tier quotas and competitive structured extraction.
* **Open-source OCR + Object Detectors:**
  * *Trade-off:* Pipeline fragmentation; requires chaining multiple disparate models (YOLO + DeepSORT + BLIP) instead of a unified multimodal perception layer.

---

## 2. Structured Pydantic Output Enforcement

### Decision
Enforce all VLM perception outputs through strict Pydantic v2 data models (`RawFrameAnalysis`, `Detection`, `FrameAnalysis`) at the API boundary before persistence.

### Why Structured Output?
1. **Deterministic Downstream Processing:** Downstream security rules and database insertion queries require guaranteed field types (`object_type`, `activity`, `confidence`, `visual_evidence`).
2. **Fail-Fast Boundary Validation:** If the VLM generates hallucinated keys or invalid types (e.g., confidence > 1.0 or string confidence), Pydantic raises a `ValidationError` immediately, preventing malformed records from polluting the SQLite store.
3. **Enum-Constrained Vocabularies:** `ObjectType` (`person`, `vehicle`, `animal`, `other`, `unknown`) and `ObjectActivity` (`standing`, `walking`, `entering`, `exiting`, `inside`, `parked`, `unknown`) limit category drift.

### Alternatives Considered & Rejected
* **Unstructured Free-Text Captions with Regex:**
  * *Trade-off:* Highly fragile; natural language variation ("a car is entering" vs "a vehicle entered") breaks deterministic rules.
* **Function Calling / Tool Use:**
  * *Trade-off:* More verbose, higher roundtrip latency, and unnecessary when the model's only responsibility is emitting an analysis document for a supplied image.

---

## 3. Strict Separation of Ground Truth and VLM Data Layers

### Decision
Store simulated benchmark ground truth (`missions`, `frames`, `observations`, `alerts`) and VLM predictions (`vlm_frame_analyses`, `vlm_detections`) in dedicated, non-overlapping SQLite tables with zero foreign-key intertwining.

### Why Isolation?
1. **Preserving Benchmark Ground Truth:** The 12-frame simulated scenario (`demo_mission.json`) represents an annotated evaluation set with known answer keys for loitering and vehicle entry. Injecting model inferences into the same tables would corrupt benchmark reproducibility.
2. **Distinct Semantic Contracts:**
   * Ground truth observations have verified, persistent `track_id` values (e.g., `person_01`) and guaranteed timestamps.
   * VLM detections represent single-frame perceptual hypotheses with model-assigned confidence, subject to false positives, misses, and image-scoped IDs.
3. **Independent Schema Evolution:** VLM tables track inference metadata (`model_name`, `prompt_version`, `latency_ms`, `image_hash`) that has no meaning for simulated records.

### Alternatives Considered & Rejected
* **Unified Single Table with a `source` Flag (`source='ground_truth'` vs `source='vlm'`):**
  * *Trade-off:* Requires relaxing schema constraints (making `timestamp`, `latitude`, `longitude`, `track_id` nullable in `observations`), compromising data integrity guarantees for the verified simulation.

---

## 4. No Invented Persistent Track IDs for VLM Detections

### Decision
VLM detections receive strictly image-scoped identifiers (`{analysis_id}:det_{index}`) in storage and (`det_1`, `det_2`) in schema responses. The perception module **never** invents persistent cross-frame track IDs (such as assuming a red car in Image A is `vehicle_01` in Image B).

### Why Scoped Identity?
1. **Epistemic Honesty:** A Vision-Language Model examining independent still images has no temporal tracking context, optical flow, or feature re-identification (Re-ID) mechanism. Claiming a single-image VLM produces multi-camera or multi-frame tracking is architecturally dishonest.
2. **Separation of Concerns:** Detection (identifying what is present in one frame) is decoupled from Tracking / Data Association (linking detections across time into trajectories).
3. **Downstream Context Management:** Multi-frame correlation is the explicit responsibility of the upcoming Context Management / LangGraph Agent layer.

### Alternatives Considered & Rejected
* **LLM-Based Track ID Assignment from Prompts:**
  * *Trade-off:* High risk of identity hallucination. Prompting a model with "assign track_id to this car" across isolated calls produces non-deterministic, conflicting labels.

---

## 5. No Fabricated Telemetry or Timestamps for Downloaded Images

### Decision
For still frame images in `data/frames/` that lack camera telemetry or synchronized GPS logs, metadata fields (`captured_at`, `zone`, `latitude`, `longitude`, `altitude_m`, `frame_id`, `mission_id`) remain strictly `NULL` in `manifest.json` and in `vlm_frame_analyses`.

### Why Null Over Imputed Values?
1. **Data Integrity:** Fabricating plausible coordinates (e.g., placing `car_entering_gate.png` at 18.52043°N just because the simulated gate is there) converts synthetic assumptions into false database facts.
2. **Defensible Boundary:** When an interview panel or auditor inspects `vlm_frame_analyses`, every field is verifiable: either it came from real drone telemetry, or it is explicitly marked unknown (`NULL`).

---

## 6. Deterministic SHA-256 / Model / Prompt-Version Caching

### Decision
Every VLM analysis is indexed by a compound unique constraint:
`UNIQUE (image_hash, model_name, prompt_version)`.

### Why Compound Content Caching?
1. **Cost & Quota Protection:** Re-running ingestion or testing CLI commands on identical images costs zero API calls and returns instantaneously.
2. **Safe Prompt Invalidation:** Updating prompt guidelines (e.g., from `1.0.0` to `1.0.1` for conservative activity classification) automatically causes a cache miss, prompting re-analysis without manual database wiping.
3. **Model Variant Isolation:** Testing a new model (e.g., switching from `gemini-3.5-flash-lite` to `gemini-3.8-flash`) creates distinct records rather than overwriting existing benchmark inferences.
4. **Content-Addressable Reliability:** Using SHA-256 file hashes rather than file paths or timestamps ensures that renaming or moving an image file does not invalidate its cache.

---

## 7. Deterministic Security Rules vs. Direct LLM Evaluation

### Decision
Security rules (loitering detection in `detect_loitering` and vehicle entry counting in `count_vehicle_entries`) are implemented as deterministic, pure Python functions over indexed records, rather than prompting an LLM with "Did loitering occur?".

### Why Deterministic Code?
1. **Auditable Security Standards:** Industrial perimeter security requires rigorous, explainable thresholds (e.g., continuous presence $\ge 60$ seconds, max observation gap $\le 45$ seconds). An LLM's non-deterministic answers cannot be certified against safety specifications.
2. **Observation Gap Defense:** As noted in `app/rules.py`, discrete drone samples cannot prove continuous physical stillness during unobserved intervals. Deterministic rules explicitly encode this operational constraint.
3. **Execution Cost & Zero Latency:** Evaluating thousands of stored observations via deterministic set and windowing logic takes milliseconds and zero API cost.

---

## 8. SQLite as the Primary Data Store

### Decision
Use local SQLite with strict `PRAGMA foreign_keys = ON` and context-managed transactions (`connection_scope`).

### Why SQLite?
1. **Self-Contained & Zero Dependencies:** Operates without requiring Docker containers, external database servers (PostgreSQL/MySQL), or cloud network configuration. The entire application runs out-of-the-box on any developer workstation.
2. **ACID Transactions:** Full atomicity on multi-table inserts (`insert_vlm_analysis` writes parent and children in a single transaction).
3. **Rich Query Capabilities:** Native support for compound indexes (`idx_frames_mission_timestamp`, `idx_vlm_analyses_hash`), joins, and aggregations.
4. **Portability:** The database file (`data/drone_security.db`) can be inspected, copied, or backed up directly.

---

## 9. Conservative Still-Frame Activity Classification (Prompt v1.0.1)

### Decision
In Prompt `1.0.1`, still-frame activity classification rules were tightened:
* `entering` and `exiting` strictly require visible threshold-straddling with an open gate.
* A vehicle or person merely near a gate without physical crossing evidence must be marked `unknown` or `standing`.
* Proximity cannot be equated with transit.

### Why?
In the initial v1.0.0 live run on `car_entering_gate.png`, Gemini classified a white truck as `entering` despite the vehicle simply being on the approach road with no visible gate threshold breach. Single still images lack velocity vectors. Over-interpreting spatial proximity as movement leads to false security alerts. Prompt v1.0.1 enforces physical visual discipline.

