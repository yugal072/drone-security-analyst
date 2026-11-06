# Drone Security Analyst — Architecture

**Status:** design only. Application code is not implemented yet.  
**Current prototype:** Python standard library and SQLite, fed by simulated frames.  
**Later stage:** a real vision-language model (VLM), live drone connectivity, and a LangGraph analyst. None of those exist in this repository.

The processing pipeline depends on a structured observation, not on how that observation was produced. A simulator fills that structure now. A VLM adapter can fill the same structure later without changing storage or rules.

## 1. Component responsibilities

### Simulated data source — current prototype

Reads a local scenario. Each record is a stand-in for one video frame: stable `mission_id`, `drone_id`, and `frame_id`; an ISO 8601 timestamp with timezone; telemetry (position and related flight fields); a text description of the frame; and zero or more objects with an explicit `track_id` and category.

This component does not decode video and does not talk to a drone.

### Ingestion and validation — current prototype

Checks the scenario before anything is stored. It rejects missing IDs, timestamps without a timezone, telemetry that cannot be paired with the frame, and objects that have no `track_id`. Valid records are written so that inserting the same frame, observation, or alert again is a no-op.

### Telemetry synchronization — current prototype

Binds each frame to the telemetry sample that shares its timestamp. The stored observation then has both “what was described” and “where the drone was.” If the timestamps do not line up inside a small, explicit tolerance, the frame is rejected rather than attached to the wrong place.

### Vision / perception interface — boundary, simulated tonight

The only type the rest of the pipeline accepts is a structured observation: frame identity, time, description text, and tracks that already carry `track_id`.

Tonight the simulator is the only implementation of this interface. Tomorrow a VLM may read real pixels and emit the same structure. Rules and storage must not branch on which implementation ran. Description text is stored as evidence. It is not an identity key.

### Context management — current prototype

Keeps a short history per `track_id` inside a mission: which frames it appeared in, where it was, and its category. A new frame updates the matching track. A different `track_id` is a different object even when the words in the description look alike.

### Deterministic security rules — current prototype

Pure checks over stored context, zones, and telemetry. Examples of the kind of rule the prototype will encode (exact rule set is chosen when that module is built): an object category inside a restricted zone, or a track that remains in a zone across a minimum number of frames. The same inputs always yield the same alerts. There is no model call inside a rule.

### SQLite storage — current prototype

Local database for frames, observations, track context, and alerts. Primary keys are the stable IDs so writes are idempotent. Indexes support lookup by timestamp, location, and object (`track_id`, category).

### Alerts — current prototype

An alert is a stored row produced by a rule: rule name, severity, `track_id`, `frame_id`, timestamp, and location. Operators read alerts from storage. Creating the same logical alert twice does not insert a second row.

### LangGraph analyst agent — planned next, not built

A later component that reads SQLite and answers historical questions in conversation. It is outside the current prototype. No agent framework is a dependency of ingestion, rules, or storage.

Also planned later, and not wired in: a live drone feed in place of the scenario file, and a VLM adapter behind the perception interface.

## 2. Data flow

```mermaid
flowchart TD
  subgraph now [Current prototype]
    source[Simulated data source]
    ingest[Ingestion and validation]
    sync[Telemetry synchronization]
    vision[Vision / perception interface]
    context[Context management]
    rules[Deterministic security rules]
    db[(SQLite storage)]
    alerts[Alerts]
  end
  subgraph later [Planned next]
    drone[Live drone feed]
    vlm[VLM adapter]
    agent[LangGraph analyst agent]
  end

  source --> ingest
  ingest --> sync
  ingest --> vision
  sync --> context
  vision --> context
  sync --> db
  vision --> db
  context --> db
  context --> rules
  rules --> alerts
  alerts --> db

  drone -.-> ingest
  vlm -.-> vision
  db -.-> agent
```

Solid arrows are the current prototype’s path. Dotted arrows are replacements or additions that are not implemented. The live feed would enter through ingestion. The VLM would sit behind the same perception interface. The analyst would only read the database.

## 3. What is in which stage

| Component | Stage | Notes |
| --- | --- | --- |
| Simulated data source | Current prototype | Text frames and supplied track IDs |
| Ingestion and validation | Current prototype | Reject bad records; idempotent writes |
| Telemetry synchronization | Current prototype | Pair frame time with drone telemetry |
| Vision / perception interface | Current prototype | Simulator + Gemini Vision analyzer (`app/perception/`) |
| Dedicated VLM storage | Current prototype | `vlm_frame_analyses` and `vlm_detections` tables in SQLite |
| VLM Frame Ingestion | Current prototype | Image manifest, SHA-256 caching, single-image CLI |
| Context management | Current prototype | State keyed by `track_id` |
| Deterministic security rules | Current prototype | Loitering continuity (45s gap) & vehicle entry counting |
| SQLite storage | Current prototype | Frames, observations, context, alerts, VLM tables, indexes |
| Alerts | Current prototype | Stored output of rules with `track_id` preservation |
| Live drone connectivity | Planned next | Not a data source in this version |
| LangGraph analyst agent | Planned next | Question answering over stored history |

## 4. VLM Perception and Storage Architecture

To preserve the 12-frame ground-truth simulation without data pollution, real image perception uses dedicated tables and explicit provenance:

1. **Image Manifest (`data/frames/manifest.json`):**
   - Catalogues local frame images.
   - Retains strict integrity: missing metadata (GPS, capture time, zone) remains `null` rather than fabricated.
   - Prevents path traversal vulnerabilities.

2. **Dedicated Storage Tables:**
   - `vlm_frame_analyses`: Stores visual captions, model identifier, prompt version, execution latency, and file hash. Keyed by `UNIQUE(image_hash, model_name, prompt_version)` for zero-cost idempotent caching.
   - `vlm_detections`: Stores image-scoped detections (`det_1`, `det_2`, ...) with category, color, posture/activity, confidence, and grounded visual evidence. Does NOT assign persistent track IDs.

3. **Ground-Truth vs Model Isolation:**
   - Ground truth resides in `missions`, `frames`, `observations`, and `alerts`.
   - VLM model predictions reside in `vlm_frame_analyses` and `vlm_detections`.
   - Downstream tracking agents can link un-tracked VLM detections across frames into continuous tracks without corrupting the benchmark test answer key.

## 5. Design constraints

- Python 3.11 or a compatible Python 3. Current prototype libraries: `sqlite3`, `json`, `datetime`, `pathlib`, `argparse`, `dataclasses`, `unittest`.
- No API keys in source code. This version does not call a paid model API.
- Timestamps are ISO 8601 with timezone information.
- Identity of a mission, drone, frame, or object comes only from the IDs in the scenario.
- The pipeline stays independent of the perception backend so a VLM can be added later without rewriting storage or rules.
