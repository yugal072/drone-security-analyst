# Drone Security Analyst: Project Overview

## What this project is

Drone Security Analyst is a local Python prototype for organizing drone-surveillance evidence and helping an operator investigate it. It has three implemented workflows:

1. Load a **simulated mission** from JSON, store its frames and supplied object observations in SQLite, and run deterministic security checks.
2. Analyze **individual image files** with Google's Gemini Vision API, then save captions and image-scoped detections in separate SQLite tables.
3. Ask a **Gemini-powered LangGraph analyst** questions about the records already stored in SQLite using read-only retrieval tools.

The project is a prototype, not a live drone-control system. The sample mission explicitly labels itself simulated, and the sample image manifest leaves mission, time, zone, and GPS fields null. The code does not connect to a drone, receive live video, or synchronize an independent telemetry stream.

This overview follows the current Python implementation. Some older design documents still describe the VLM and analyst agent as future work; the code now includes both. Existing documentation was left untouched in this phase.

## What it can do today

| Workflow | Implemented behavior | Main entry points |
|---|---|---|
| Simulated mission | Validates a complete scenario before writing; stores mission, frame, and observation rows; checks for repeated IDs and timezone-aware timestamps. | [`validate_scenario`](../app/ingestion.py#L48), [`ingest_mission`](../app/ingestion.py#L94), [`run_pipeline`](../app/main.py#L27) |
| Rule checks | Finds continuous observations of a standing person at `main_gate` that meet configured duration and continuity thresholds; counts observations marked `entering` for a selected vehicle track. | [`detect_loitering`](../app/rules.py#L26), [`count_vehicle_entries`](../app/rules.py#L121) |
| Image perception | Analyzes supported still images, requests structured Gemini output, and records captions, detections, and model metadata. | [`GeminiVisionAnalyzer`](../app/perception/gemini_analyzer.py#L36), [`ingest_vlm_frames`](../app/perception/ingestion.py#L114), [`analyze_images.py`](../scripts/analyze_images.py#L211) |
| Historical questions | Runs a one-shot or interactive analyst CLI. The model can use seven read-only tools to query mission context, histories, alerts, observations, frames, VLM detections, and database summaries. | [`create_analyst_agent`](../app/agent/graph.py#L193), [`ALL_TOOLS`](../app/agent/tools.py#L377), [`run_agent.py`](../scripts/run_agent.py#L99) |

These are capabilities implemented in source, not a claim that external Gemini calls have been exercised in this documentation phase.

## High-level design

```mermaid
flowchart TD
    subgraph mission["Simulated mission workflow"]
        JSON["Scenario JSON<br/>mission, frames, supplied tracks"] --> VALIDATE["Load and validate"]
        VALIDATE --> REPO["Repository insert/query functions"]
        REPO --> DB[("SQLite evidence database")]
        DB --> RULES["Deterministic rules"]
        RULES --> ALERTS["Stored alerts"]
    end

    subgraph perception["Still-image perception workflow"]
        IMAGE["Image files + manifest"] --> INGEST["Image ingestion and SHA-256 cache check"]
        INGEST --> VISION["Gemini Vision<br/>structured Pydantic result"]
        VISION --> VLMDB["vlm_frame_analyses<br/>vlm_detections"]
    end
    VLMDB --> DB

    subgraph analyst["Historical analyst workflow"]
        CLI["Analyst CLI"] --> GRAPH["LangGraph state graph"]
        GRAPH --> CHAT["Gemini chat model"]
        GRAPH --> TOOLS["Read-only retrieval tools"]
        TOOLS --> DB
        GRAPH --> CHECKPOINT[("Separate SQLite<br/>conversation checkpointer")]
    end
```

The evidence database has two distinct data layers. The simulated layer uses `missions`, `frames`, `observations`, and `alerts`. The perception layer uses `vlm_frame_analyses` and `vlm_detections`. Both live in the same default SQLite database, but the schema does not link a VLM detection to a ground-truth observation. The VLM analysis may carry optional mission/frame metadata, but the supplied manifest currently leaves that metadata empty. The analyst conversation checkpointer uses a different SQLite file.

### Why the layers are separate

In the simulated mission, a record such as `person_01` is assigned by the scenario and remains the same track across its frames. In image analysis, a detection such as `det_1` refers only to one analyzed image. The analyzer does not match that detection to an object in another image. Keeping these as separate records helps avoid presenting a model's single-frame prediction as verified tracking history.

## Implementation map

| Location | Responsibility |
|---|---|
| [`app/ingestion.py`](../app/ingestion.py) | Reads and validates mission JSON; passes valid mission, frame, and observation data to storage. |
| [`app/main.py`](../app/main.py) | Command-line entry point for the simulated mission workflow. |
| [`app/rules.py`](../app/rules.py) | Deterministic loitering detection and vehicle-entry counting. |
| [`app/database.py`](../app/database.py) | SQLite schema, connection setup, foreign-key enforcement, and alert-table migration. |
| [`app/repository.py`](../app/repository.py) | Insert, search, history, alert, and VLM database operations. |
| [`app/context/`](../app/context/manager.py#L33) | Rebuilds mission and track context from stored ground-truth observations and groups observations into episodes. |
| [`app/perception/`](../app/perception/gemini_analyzer.py#L36) | Gemini image analyzer, structured data models, prompts, and image-ingestion workflow. |
| [`app/agent/`](../app/agent/graph.py#L193) | LangGraph workflow, Gemini chat-model setup, evidence state, read-only tools, and citation checks. |
| [`scripts/analyze_images.py`](../scripts/analyze_images.py#L44) | CLI for selecting image inputs and running or previewing image ingestion. |
| [`scripts/run_agent.py`](../scripts/run_agent.py#L34) | One-shot and interactive analyst CLI. |
| [`tests/`](../tests/) | Unit and integration-style tests for the pipeline, database repository, context manager, perception, ingestion, and agent. |

## Running the local workflows

The repository's [`README.md`](../README.md) contains its setup instructions. Source-level entry points include:

```powershell
# Process the default simulated mission and run its rule checks
python -m app.main

# Preview image-ingestion work
python scripts/analyze_images.py --dry-run

# Analyze an image; a configured Gemini API key is required for a live call
python scripts/analyze_images.py --limit 1

# Ask one question about records already in SQLite
python scripts/run_agent.py --mission-id MISSION-001 --question "What was observed?"

# Start an interactive analyst session
python scripts/run_agent.py --mission-id MISSION-001 --interactive
```

The image command defaults to a one-image processing limit; processing all images requires `--all --confirm-all`. A dry run skips Gemini inference and does not insert analysis/detection records, but the ingestion function initializes the requested database before it reaches its dry-run branch. Therefore, a dry run can create the SQLite file or initialize its schema.

The analyst command also needs a configured Gemini API key because the analyst itself uses a Gemini chat model. Its retrieval tools read existing records; running the agent does not ingest images or missions for the operator.

## Current rules and data boundaries

- **Loitering rule:** an observation must be a `person`, have `activity="standing"`, and be in `zone="main_gate"`. Consecutive qualifying observations are treated as one episode only when their gap is at most 45 seconds. The first-to-last observed duration must reach 60 seconds to create an alert. These are sample-time observations: they cannot prove continuous physical stillness between frames. See the constants and rule implementation in [`app/rules.py`](../app/rules.py#L16).
- **Vehicle entry count:** counts stored observations where the selected track is a `vehicle` and its activity is `entering`. It counts marked observations; it is not a vision model or a physical gate-crossing sensor. See [`count_vehicle_entries`](../app/rules.py#L121).
- **Context episodes:** [`ContextManager`](../app/context/manager.py#L33) groups a track's observations when activity and zone match and consecutive timestamps are no more than 45 seconds apart. This is reconstructed from supplied track IDs; it is not a visual re-identification algorithm.
- **Still-image activity:** perception prompts explicitly restrict what can be inferred from one still frame. In particular, a single image cannot establish movement, duration, direction, or intent; uncertain activity should be reported as `unknown`. See [`SYSTEM_INSTRUCTION`](../app/perception/prompts.py#L7) and the [`ObjectActivity`](../app/perception/schemas.py#L19) enum.
- **Unknown image metadata:** manifest fields such as `mission_id`, `captured_at`, zone, and GPS remain null when the image source does not supply them. The sample manifest shows this directly in [`manifest.json`](../data/frames/manifest.json).
- **Analyst citations:** the graph records evidence identifiers returned by tools and checks cited frame IDs, alert IDs, and VLM IDs against that registry. This is an identifier check, not a general proof that every sentence in an answer is factually correct. See [`final_guard_node`](../app/agent/graph.py#L127).

## Limitations and non-goals

1. **No live drone integration:** inputs are local JSON scenarios and image files. No flight controller, video stream, or separate telemetry source is connected.
2. **No cross-image tracking for VLM detections:** each image is analyzed independently. A real tracker or data-association component would be needed to connect detections over time.
3. **Discrete observations limit behavioral claims:** rules operate on labels and timestamps supplied for individual frames. They do not prove behavior during periods with no observations.
4. **Rules are narrow and fixed:** the implemented loitering check is limited to standing people in `main_gate`; the vehicle function counts pre-labeled `entering` observations. The code does not provide a general configurable security-rules engine.
5. **Gemini use is external and credential-dependent:** image perception and analyst responses require API access. The source defines the integrations, but this phase did not make a live request or verify current credentials, model availability, quotas, or billing behavior.
6. **SQLite is local prototype storage:** the checkpointer documentation describes it as suitable for a local single-user prototype, not a distributed production service. No hosted database, authentication layer, or web application is present in the inspected source tree.
7. **Dry-run is not a zero-touch database operation:** it skips inference and result inserts, but currently calls database initialization before previewing.
8. **Scenario validation is not a single mission-wide database transaction:** the whole scenario is validated before insertion begins, but the ingestion then invokes repository writes separately. An unexpected storage failure partway through valid-data insertion can leave earlier writes committed.
9. **Agent grounding has a defined scope:** the final guard checks recognized frame, alert, and VLM identifiers. It does not independently verify every natural-language assertion or parse track-ID citations in the same way.

## What was and was not verified for this phase

- The application modules, entry points, schema definitions, scenario sample, image manifest, dependency list, existing documentation, and test file inventory were inspected.
- No application source, tests, configuration, or existing documentation were changed.
- No test suite was run because this is a documentation-only phase.
- No live Gemini API request was made. API credentials and live model behavior were not verified.
- The current contents of SQLite database files were not used to make claims about record counts or recent runtime results.

## Related documentation

- [System Architecture](./SYSTEM_ARCHITECTURE.md) explains the structural components, data stores, and design boundaries.
- [Agent Execution Flow](./AGENT_EXECUTION_FLOW.md) details graph construction and runtime message transitions.
- [Developer Glossary](./DEVELOPER_GLOSSARY.md) defines project terms with code examples.
- [Tools and Data Sources](./TOOLS_AND_DATA_SOURCES.md) details the read-only database tools and data layers.
- [Bug Fixes and Changelog](./BUG_FIXES_AND_CHANGELOG.md) documents the 4 recent live issues and architectural resolutions.
