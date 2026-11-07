# Bug Fixes and Changelog

This document provides an engineering record of the four major issues discovered during live testing of the LangGraph Analyst Agent and the architectural corrections implemented to resolve them.

---

## Issue Summary Matrix

| Issue ID | Problem Area | Root Cause | Key Files Modified | Regression Tests |
|---|---|---|---|---|
| **ISSUE-01** | VLM Detection Duplication | LLM passed `latest_only=False` to tool, returning both prompt v1.0.0 (5 dets) and v1.0.1 (8 dets) as 13 duplicates. | [`app/agent/tools.py`](../app/agent/tools.py) | 3 tests in [`tests/test_agent.py#L340`](../tests/test_agent.py#L340) |
| **ISSUE-02** | False Grounding Audit Warnings | Citation regex only matched analysis IDs; `final_guard_node` ignored `detection_ids` set. | [`app/agent/graph.py`](../app/agent/graph.py) | 2 tests in [`tests/test_agent.py#L388`](../tests/test_agent.py#L388) |
| **ISSUE-03** | Negative Query Over-Attribution | VLM frame images have `NULL mission_id`; queries with `mission_id='MISSION-001'` returned 0 detections, leading model to confuse mission absence with database absence. | [`app/agent/prompts.py`](../app/agent/prompts.py) | 2 tests in [`tests/test_agent.py#L442`](../tests/test_agent.py#L442) |
| **ISSUE-04** | Fixed-Sampling Temperature Warning & Missing Import | `temperature=0.0` passed to fixed-sampling model; missing `Any` import in `model.py`. | [`app/agent/model.py`](../app/agent/model.py) | 2 tests in [`tests/test_agent.py#L464`](../tests/test_agent.py#L464) |

---

## Detailed Issue Analysis

---

### ISSUE-01: VLM Detection Deduplication and `latest_only`

#### Original Problem
When an operator asked about vehicles in `car_entering_gate.png`, the agent returned 13 detections. In reality, the physical image only contained 8 vehicles. The image had been analyzed under prompt version 1.0.0 (producing 5 detections) and subsequently re-analyzed under prompt version 1.0.1 (producing 8 detections). Both sets of detections were being combined.

#### Root Cause
The `search_vlm_detections` tool originally included a parameter `latest_only: bool = True`. During live execution, the Gemini model emitted tool calls with `latest_only=False`, bypassing deduplication and retrieving all historical rows.

#### Actual Changes
1. **Removed `latest_only` parameter entirely** from [`search_vlm_detections`](../app/agent/tools.py#L229). The LLM cannot disable deduplication if the parameter does not exist in its function schema.
2. **Always-On Deduplication:** The tool groups rows by `image_name` and filters for `processed_at == latest_processed_at` by default.
3. **Explicit Historical Inspection:** Detections from an older analysis are returned **only** if the operator explicitly specifies a `prompt_version` parameter (e.g. `prompt_version="1.0.0"`).
4. Added an explicit `image_name` parameter for targeted filtering.

#### Before vs. After Behavior
- **Before:** Default tool call without arguments returned 13 detections combining prompt versions v1.0.0 and v1.0.1.
- **After:** Default tool call returns exactly the 8 detections from the latest analysis (v1.0.1).

#### Regression Tests Added
- `test_search_vlm_detections_no_latest_only_parameter` ([`tests/test_agent.py#L344`](../tests/test_agent.py#L344)): Asserts structural absence of `latest_only`.
- `test_search_vlm_detections_default_returns_latest_only` ([`tests/test_agent.py#L357`](../tests/test_agent.py#L357)): Verifies 8 results returned by default.
- `test_search_vlm_detections_with_explicit_prompt_version_returns_historical` ([`tests/test_agent.py#L372`](../tests/test_agent.py#L372)): Verifies 5 historical detections returned when `prompt_version='1.0.0'` is requested.

---

### ISSUE-02: False Grounding Audit Warnings on Composite VLM Detection IDs

#### Original Problem
When the agent cited genuine VLM detections such as `[det: VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1]`, [`final_guard_node`](../app/agent/graph.py#L127) flagged every single detection as unverified:
```markdown
> [!WARNING]
> Deterministic Grounding Audit: The following cited identifier(s) were NOT verified in the tool retrieval registry: VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1
```

#### Root Cause
1. In [`app/agent/graph.py`](../app/agent/graph.py), the citation regex `RE_ANALYSIS_ID = re.compile(r"\bVLM-[a-f0-9]{12}-[^\s:]+\b")` stopped at the colon (`:`) and failed to match composite detection IDs (`...:det_1`).
2. Even when identifiers were matched, `final_guard_node` only audited against `known_analyses`, completely ignoring `known_detections` in the registry.

#### Actual Changes
1. Replaced the restrictive regex with:
   ```python
   # app/agent/graph.py line 24
   RE_VLM_IDENTIFIER = re.compile(r"\bVLM-[a-f0-9]{12}[^\s,\]\)\"']*\b")
   ```
   This regex matches both pure analysis IDs and composite detection IDs.
2. Updated [`final_guard_node`](../app/agent/graph.py#L137):
   ```python
   known_vlm_identifiers = known_analyses | known_detections
   unverified_vlm = cited_vlm - known_vlm_identifiers
   ```
   Now citations are checked against the union of retrieved analysis IDs and detection IDs.

#### Test Fixture Correction vs. Production Bug
During unit testing of this fix, a test failed because the test fixture placed the `AIMessage` immediately after the `ToolMessage` before running `collect_tool_evidence_node`. Because `collect_tool_evidence_node` scans backward and breaks at the first non-`ToolMessage`, the test fixture failed to extract evidence. Updating the unit test to simulate the correct node execution order resolved the test failure while validating the production fix.

#### Regression Tests Added
- `test_final_guard_passes_genuine_vlm_detection_citations` ([`tests/test_agent.py#L388`](../tests/test_agent.py#L388)): Confirms genuine detection IDs pass without warning.
- `test_final_guard_flags_fabricated_vlm_detection_id` ([`tests/test_agent.py#L442`](../tests/test_agent.py#L442)): Confirms fabricated detection IDs are flagged.

---

### ISSUE-03: Negative Query Precision and NULL Mission IDs in VLM Records

#### Original Problem
When asked: *"Was a red bus detected near the main gate?"*, the model initially attempted `search_vlm_detections(mission_id="MISSION-001")`, which returned 0 results because downloaded frame images have `mission_id = NULL` in SQLite. The model then risked concluding that the red bus was absent from MISSION-001 when in fact the vision table had not been queried without the mission filter.

#### Root Cause
Downloaded benchmark images in [`data/frames/manifest.json`](../data/frames/manifest.json) have `mission_id`, `zone`, and `captured_at` set to `null`. The system prompt lacked guidance distinguishing between mission-calibrated ground truth and uncalibrated single-frame VLM predictions.

#### Actual Changes
In [`app/agent/prompts.py`](../app/agent/prompts.py#L12), extended `SYSTEM_PROMPT` with explicit instructions:
```markdown
- Precise Negative Queries: If asked whether an unobserved object (e.g. a red bus) was present, state that no matching records were found in the database. Distinguish between:
  * Ground-truth observations for the specified mission (e.g. MISSION-001).
  * Single-frame VLM predictions (which may lack mission, zone, or timestamp calibration).
  Never claim that absence of a database record is definitive proof that an object physically never existed.
- Downloaded images in data/frames/ currently have NULL mission_id, zone, and timestamp metadata. Do NOT falsely attribute downloaded frame images or VLM detections to MISSION-001.
```

#### Regression Tests Added
- `test_vlm_detections_without_mission_id_returns_results` ([`tests/test_agent.py#L444`](../tests/test_agent.py#L444)): Confirms VLM results return when no `mission_id` is passed.
- `test_vlm_detections_with_wrong_mission_returns_empty` ([`tests/test_agent.py#L454`](../tests/test_agent.py#L454)): Confirms `mission_id="MISSION-001"` returns 0 results for VLM records.

---

### ISSUE-04: Fixed-Sampling Temperature Warning and Missing `Any` Import

#### Original Problem
1. When running the agent with `gemini-3.5-flash-lite`, LangChain emitted a runtime warning:
   ```text
   UserWarning: Model 'gemini-3.5-flash-lite' uses fixed sampling defaults. Temperature will be ignored.
   ```
2. In [`app/agent/model.py`](../app/agent/model.py), the type annotation `kwargs: dict[str, Any]` was used without importing `Any` from `typing`.

#### Root Cause
`get_agent_model` passed `temperature=0.0` unconditionally to `ChatGoogleGenerativeAI`. Because `gemini-3.5-flash-lite` has fixed internal sampling, passing temperature triggers a LangChain warning.

#### Actual Changes
1. In [`app/agent/model.py`](../app/agent/model.py#L3):
   Added `from typing import Any`.
2. In [`app/agent/model.py`](../app/agent/model.py#L11-L43):
   Changed signature to `temperature: float | None = None`. Omitted `"temperature"` from `kwargs` unless explicitly supplied by the caller.

#### Before vs. After Behavior
- **Before:** Terminal printed noisy `UserWarning` on every agent execution turn.
- **After:** Clean terminal output with zero temperature warnings.

#### Regression Tests Added
- `test_model_factory_no_temperature_by_default` ([`tests/test_agent.py#L464`](../tests/test_agent.py#L464))
- `test_model_factory_passes_temperature_when_explicitly_set` ([`tests/test_agent.py#L485`](../tests/test_agent.py#L485))

---

## Related Documentation

- [Testing and Validation](./TESTING_AND_VALIDATION.md) — Comprehensive guide to the 72 automated tests.
- [Agent Execution Flow](./AGENT_EXECUTION_FLOW.md) — How the citation guard and evidence registry operate.
- [Model and VLM Integration](./MODEL_AND_VLM_INTEGRATION.md) — Details on the model factory and prompt versions.

