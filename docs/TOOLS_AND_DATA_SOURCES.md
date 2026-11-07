# Tools and Data Sources

This document provides a comprehensive technical reference for the data layers and the seven read-only database tools available to the Drone Security Analyst Agent.

All tools are implemented in [`app/agent/tools.py`](../app/agent/tools.py) and exposed to the LangGraph agent via the [`ALL_TOOLS`](../app/agent/tools.py#L377) list.

---

## 1. Two Distinct Data Layers

The application's SQLite database (`data/drone_security.db`) contains two fundamentally different data layers. Understanding the distinction between them is critical for querying and interpreting results.

```mermaid
flowchart TD
    subgraph GT ["1. Ground-Truth Surveillance Layer (Calibrated)"]
        M[missions] --> F[frames]
        F --> O[observations]
        M --> A[alerts]
    end

    subgraph VLM ["2. VLM Perception Layer (Single-Frame Predictions)"]
        VA[vlm_frame_analyses] --> VD[vlm_detections]
    end

    style GT fill:#e1f5fe,stroke:#0288d1
    style VLM fill:#fff3e0,stroke:#f57c00
```

### Layer Comparison Matrix

| Property | Ground-Truth Layer (`observations`) | VLM Perception Layer (`vlm_detections`) |
|---|---|---|
| **Origin** | Mission simulation scenario ([`data/scenarios/demo_mission.json`](../data/scenarios/demo_mission.json)) | Multimodal Gemini Vision API via [`GeminiVisionAnalyzer`](../app/perception/gemini_analyzer.py#L36) |
| **Object Tracking** | **Yes:** Objects possess verified cross-frame identities (`track_id`, e.g. `person_01`, `vehicle_01`) | **No:** Predictions are strictly scoped to a single still image (`det_1`, `det_2`) |
| **Temporal Context** | Discrete timestamps on every frame; continuous observation episodes reconstructed by [`ContextManager`](../app/context/manager.py#L33) | Single-frame timestamp (if provided in manifest); otherwise `captured_at` is NULL |
| **Spatial / Mission Context** | Explicitly linked to a `mission_id` (e.g. `MISSION-001`) and site `zone` (e.g. `main_gate`) | Downloaded benchmark frames currently have `mission_id = NULL` and `zone = NULL` in database |
| **Security Alerts** | Evaluated deterministically by [`app/rules.py`](../app/rules.py) (e.g. loitering detection) | Not evaluated by security rules; visual predictions only |

> [!IMPORTANT]
> **No Automatic Entity Fusion:** The database schema intentionally does **not** link VLM detections to ground-truth observations. A detection of a white pickup truck in an image cannot be assumed to be `vehicle_01` without verified multi-sensor tracking.

---

## 2. Evidence Provenance Protocol

Every tool in the analyst agent adheres to a strict output contract:
1. Returns a JSON-serializable Python dictionary.
2. Contains either a `"data"` key or an `"error"` key.
3. Contains an `"evidence_provenance"` metadata dictionary registering exact database primary keys.

### Provenance Structure
```json
{
  "data": { ... },
  "evidence_provenance": {
    "source_type": "ground_truth",
    "frame_ids": ["FRAME-001", "FRAME-002"],
    "track_ids": ["person_01"],
    "alert_ids": ["MISSION-001|loitering|person_01|..."],
    "analysis_ids": [],
    "detection_ids": []
  }
}
```

This provenance block is consumed by [`collect_tool_evidence_node`](../app/agent/graph.py#L44) to update `AgentState["evidence_refs"]`, which [`final_guard_node`](../app/agent/graph.py#L127) uses to verify citations.

---

## 3. Tool Specifications

### Tool 1: `get_mission_context`

- **Purpose:** Reconstructs the entire operational context for a given mission, including all active tracks, duration, observed zones, activity summaries, and security alerts.
- **Implementation:** [`app/agent/tools.py` line 27](../app/agent/tools.py#L27)
- **Data Source:** [`ContextManager`](../app/context/manager.py#L33) querying `missions`, `frames`, `observations`, and `alerts` tables.
- **Parameters:**
  | Parameter | Type | Required | Description |
  |---|---|---|---|
  | `mission_id` | `str` | Yes | Identifier of the mission (e.g. `"MISSION-001"`). |

- **Sample Output Data:**
  ```json
  {
    "mission_id": "MISSION-001",
    "first_observed": "2026-11-06T00:00:00+05:30",
    "last_observed": "2026-11-06T14:00:10+05:30",
    "track_count": 3,
    "tracks": {
      "person_01": {
        "object_type": "person",
        "first_seen": "2026-11-06T00:00:00+05:30",
        "last_seen": "2026-11-06T00:01:30+05:30",
        "observation_count": 4,
        "observed_zones": ["main_gate"],
        "observed_activities": ["standing", "walking"],
        "current_activity": "walking",
        "episodes_count": 2
      }
    },
    "alerts_count": 1,
    "alert_events": ["loitering"]
  }
  ```

---

### Tool 2: `get_object_history`

- **Purpose:** Retrieves the complete chronological lifecycle and discrete observation episodes for a single tracked entity within a mission.
- **Implementation:** [`app/agent/tools.py` line 88](../app/agent/tools.py#L88)
- **Data Source:** [`ContextManager.get_track_context()`](../app/context/manager.py#L107)
- **Parameters:**
  | Parameter | Type | Required | Description |
  |---|---|---|---|
  | `mission_id` | `str` | Yes | Target mission ID (e.g. `"MISSION-001"`). |
  | `track_id` | `str` | Yes | Target track identifier (e.g. `"person_01"`, `"vehicle_01"`). |

- **Sample Output Data:**
  ```json
  {
    "track_id": "person_01",
    "object_type": "person",
    "first_seen": "2026-11-06T00:00:00+05:30",
    "last_seen": "2026-11-06T00:01:30+05:30",
    "observation_count": 4,
    "frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003", "FRAME-004"],
    "episodes": [
      {
        "activity": "standing",
        "zone": "main_gate",
        "start_time": "2026-11-06T00:00:00+05:30",
        "end_time": "2026-11-06T00:01:00+05:30",
        "duration_seconds": 60.0,
        "observation_count": 3,
        "frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"]
      },
      {
        "activity": "walking",
        "zone": "main_gate",
        "start_time": "2026-11-06T00:01:30+05:30",
        "end_time": "2026-11-06T00:01:30+05:30",
        "duration_seconds": 0.0,
        "observation_count": 1,
        "frame_ids": ["FRAME-004"]
      }
    ]
  }
  ```

---

### Tool 3: `get_alerts`

- **Purpose:** Retrieves all verified security violation alerts triggered by deterministic rules for a mission.
- **Implementation:** [`app/agent/tools.py` line 134](../app/agent/tools.py#L134)
- **Data Source:** [`app.repository.get_alerts()`](../app/repository.py#L254) querying the `alerts` table.
- **Parameters:**
  | Parameter | Type | Required | Description |
  |---|---|---|---|
  | `mission_id` | `str` | Yes | Mission ID to inspect (e.g. `"MISSION-001"`). |

- **Sample Output Data:**
  ```json
  [
    {
      "alert_id": "MISSION-001|loitering|person_01|main_gate|2026-11-06T00:00:00+05:30|2026-11-06T00:01:00+05:30",
      "mission_id": "MISSION-001",
      "event_type": "loitering",
      "severity": "medium",
      "track_id": "person_01",
      "zone": "main_gate",
      "triggered_at": "2026-11-06T00:01:00+05:30",
      "details": {
        "duration_seconds": 60.0,
        "threshold_seconds": 60.0,
        "frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"]
      },
      "evidence_frame_ids": ["FRAME-001", "FRAME-002", "FRAME-003"]
    }
  ]
  ```

---

### Tool 4: `search_ground_truth_observations`

- **Purpose:** Flexible search across verified observations in the ground-truth table, supporting filtering by object category, zone, activity, and time window.
- **Implementation:** [`app/agent/tools.py` line 173](../app/agent/tools.py#L173)
- **Data Source:** [`app.repository.list_observations()`](../app/repository.py#L125) querying `observations` joined with `frames`.
- **Parameters:**
  | Parameter | Type | Default | Description |
  |---|---|---|---|
  | `mission_id` | `str` | *Required* | Mission ID to search. |
  | `object_type` | `str \| None` | `None` | Filter by category: `"person"`, `"vehicle"`. |
  | `zone` | `str \| None` | `None` | Filter by zone: `"main_gate"`, `"warehouse"`. |
  | `activity` | `str \| None` | `None` | Filter by activity: `"standing"`, `"walking"`, `"entering"`, `"inside"`, `"exiting"`. |
  | `start_time` | `str \| None` | `None` | ISO 8601 start timestamp filter. |
  | `end_time` | `str \| None` | `None` | ISO 8601 end timestamp filter. |
  | `limit` | `int` | `50` | Maximum rows to return (capped at `MAX_TOOL_RESULT_LIMIT = 50`). |

---

### Tool 5: `search_vlm_detections`

- **Purpose:** Searches visual detections generated by Gemini Vision from analyzed still images.
- **Implementation:** [`app/agent/tools.py` line 229](../app/agent/tools.py#L229)
- **Data Source:** [`app.repository.search_vlm_detections()`](../app/repository.py#L487) querying `vlm_detections` and `vlm_frame_analyses`.
- **Parameters:**
  | Parameter | Type | Default | Description |
  |---|---|---|---|
  | `object_type` | `str \| None` | `None` | Filter by object category (`"vehicle"`, `"person"`). |
  | `color` | `str \| None` | `None` | Filter by object color attribute (e.g. `"white"`). |
  | `activity` | `str \| None` | `None` | Filter by observed activity. |
  | `zone` | `str \| None` | `None` | Filter by zone (if calibrated). |
  | `mission_id` | `str \| None` | `None` | Filter by mission. **Note:** Downloaded benchmark images have `mission_id = NULL`; leaving this empty searches all analyzed images. |
  | `image_name` | `str \| None` | `None` | Filter by image filename (e.g. `"car_entering_gate.png"`). |
  | `prompt_version` | `str \| None` | `None` | Explicit prompt version for historical audit (e.g. `"1.0.0"`). Omit for latest. |
  | `limit` | `int` | `50` | Maximum rows to return (capped at 50). |

#### Critical Architectural Guards in `search_vlm_detections`
1. **Always-On Deduplication:** The tool groups results by `image_name` and returns detections **only from the latest analysis** (highest `processed_at`). This prevents inflating object counts when the same image is analyzed under prompt v1.0.0 (5 detections) and v1.0.1 (8 detections).
2. **No `latest_only` Parameter:** The `latest_only: bool` parameter was intentionally removed so the LLM cannot disable deduplication.
3. **Composite Detection IDs:** Each detection returns an identifier formatted as `{analysis_id}:det_{N}` (e.g. `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1`), registered in `detection_ids` provenance.

---

### Tool 6: `search_frames`

- **Purpose:** Searches individual drone surveillance video frames by mission, zone, timestamp interval, or object type observed in that frame.
- **Implementation:** [`app/agent/tools.py` line 307](../app/agent/tools.py#L307)
- **Data Source:** [`app.repository.search_frames()`](../app/repository.py#L182) querying the `frames` table.
- **Parameters:**
  | Parameter | Type | Default | Description |
  |---|---|---|---|
  | `mission_id` | `str` | *Required* | Mission identifier. |
  | `zone` | `str \| None` | `None` | Zone filter (e.g. `"main_gate"`). |
  | `start_time` | `str \| None` | `None` | Lower timestamp bound. |
  | `end_time` | `str \| None` | `None` | Upper timestamp bound. |
  | `object_type` | `str \| None` | `None` | Filter frames containing observations of this object type. |
  | `limit` | `int` | `50` | Maximum frames to return (capped at 50). |

- **Sample Output Data:**
  ```json
  [
    {
      "frame_id": "FRAME-001",
      "mission_id": "MISSION-001",
      "timestamp": "2026-11-06T00:00:00+05:30",
      "latitude": 12.9716,
      "longitude": 77.5946,
      "altitude_m": 25.0,
      "zone": "main_gate",
      "description": "a person is standing near the main gate"
    }
  ]
  ```

---

### Tool 7: `get_database_summary`

- **Purpose:** Retrieves overarching summary counts for both the ground-truth layer and the VLM perception layer. Ideal as a first orientation tool for broad operator questions.
- **Implementation:** [`app/agent/tools.py` line 351](../app/agent/tools.py#L351)
- **Data Source:** Combines [`repo.get_database_summary()`](../app/repository.py#L318) and [`repo.get_vlm_summary()`](../app/repository.py#L528).
- **Parameters:** *None.*
- **Sample Output Data:**
  ```json
  {
    "ground_truth_layer": {
      "missions": 1,
      "frames": 12,
      "observations": 10,
      "alerts": 1
    },
    "vlm_perception_layer": {
      "total_analyses": 2,
      "successful_analyses": 2,
      "failed_analyses": 0,
      "total_detections": 13,
      "unique_images": 1
    }
  }
  ```

---

## 4. Verification and Testing

The behavior, parameter validation, and provenance outputs of all 7 tools are thoroughly verified by offline automated tests in [`tests/test_agent.py`](../tests/test_agent.py):

| Tool Tested | Test Method | What is Verified |
|---|---|---|
| `get_mission_context` | `test_get_mission_context_returns_correct_evidence` | Returns track count (3), alert count (1), and valid provenance frame/track IDs. |
| `get_object_history` | `test_get_object_history_retrieves_person_01` | Returns 4 observations, 2 discrete episodes, and duration 60.0s. |
| `get_alerts` | `test_get_alerts_retrieves_loitering_alert` | Returns loitering alert for `person_01` in `FRAME-001` to `FRAME-003`. |
| `search_ground_truth_observations` | `test_search_ground_truth_observations_filtering` | Filters vehicle entering observations (2 found, `vehicle_01`). |
| `search_vlm_detections` | `test_search_vlm_detections_default_returns_latest_only` | Returns exactly 8 deduplicated detections from prompt v1.0.1 (not 13). |
| `search_vlm_detections` | `test_search_vlm_detections_with_explicit_prompt_version_returns_historical` | Explicit prompt `1.0.0` returns 5 historical detections. |
| `search_vlm_detections` | `test_search_vlm_detections_no_latest_only_parameter` | Confirms structural absence of `latest_only` parameter. |
| `search_frames` | `test_search_frames_filtering` | Filters frames by zone `main_gate`. |
| `get_database_summary` | `test_get_database_summary_returns_both_layers` | Confirms accurate aggregation across ground-truth and VLM tables. |

---

## Related Documentation

- [System Architecture](./SYSTEM_ARCHITECTURE.md) — Explains the SQLite database tables and foreign-key schema.
- [Agent Execution Flow](./AGENT_EXECUTION_FLOW.md) — How tools are invoked by `ToolNode` and audited by `final_guard_node`.
- [Model and VLM Integration](./MODEL_AND_VLM_INTEGRATION.md) — How Gemini Vision creates the records queried by `search_vlm_detections`.

