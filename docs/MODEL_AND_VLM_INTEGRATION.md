# Model and VLM Integration

This document details the configuration, architecture, and runtime integration of Google Gemini AI models across both subsystems of the Drone Security Analyst:
1. **Multimodal VLM Perception** via the official Google GenAI SDK (`google-genai`).
2. **Conversational Agent Reasoning** via LangChain's Google GenAI integration (`langchain-google-genai`).

---

## 1. Architectural Model Separation

The project maintains strict isolation between the **Vision Perception Model** and the **Conversational Agent Model**. They serve different purposes, have distinct schemas, and use separate environment variables:

```mermaid
flowchart LR
    subgraph VLM ["VLM Perception Subsystem"]
        ENV_VLM["GEMINI_MODEL<br/>(Default: gemini-3.5-flash-lite)"]
        SDK_VLM["google-genai Client<br/>(Official Google GenAI SDK)"]
        CLASS_VLM["GeminiVisionAnalyzer<br/>app/perception/gemini_analyzer.py"]
        PROMPT_VLM["Pydantic Response Schema<br/>RawFrameAnalysis (Structured JSON)"]
        ENV_VLM --> CLASS_VLM --> SDK_VLM --> PROMPT_VLM
    end

    subgraph AGENT ["Conversational Agent Subsystem"]
        ENV_AGENT["GEMINI_AGENT_MODEL<br/>(Default: gemini-3.5-flash-lite)"]
        SDK_AGENT["ChatGoogleGenerativeAI<br/>(LangChain Provider)"]
        FACTORY_AGENT["get_agent_model()<br/>app/agent/model.py"]
        TOOLS_AGENT["bind_tools(ALL_TOOLS)<br/>Function Calling Protocol"]
        ENV_AGENT --> FACTORY_AGENT --> SDK_AGENT --> TOOLS_AGENT
    end
```

### Subsystem Configuration Matrix

| Attribute | VLM Perception Subsystem | Conversational Analyst Subsystem |
|---|---|---|
| **Primary File** | [`app/perception/gemini_analyzer.py`](../app/perception/gemini_analyzer.py) | [`app/agent/model.py`](../app/agent/model.py) |
| **SDK / Library** | `google-genai` (official Google SDK) | `langchain-google-genai` (`ChatGoogleGenerativeAI`) |
| **Model Environment Var** | `GEMINI_MODEL` | `GEMINI_AGENT_MODEL` |
| **Fallback Default** | `"gemini-3.5-flash-lite"` | `"gemini-3.5-flash-lite"` |
| **Input Modality** | Multimodal: Image bytes (`image/png`, `image/jpeg`) + text prompt | Text: Chat messages list (`SystemMessage`, `HumanMessage`, `AIMessage`, `ToolMessage`) |
| **Output Protocol** | Constrained JSON enforced by Gemini `response_schema=RawFrameAnalysis` | Tool calls (JSON function arguments) or natural language answer |
| **Temperature** | Model default (fixed sampling) | `None` (omitted from kwargs to avoid warning on fixed-sampling models) |
| **Execution Trigger** | Offline batch CLI: `python scripts/analyze_images.py` | Online query CLI: `python scripts/run_agent.py` |

---

## 2. Multimodal VLM Perception Engine

### Implementation: `GeminiVisionAnalyzer`

The class [`GeminiVisionAnalyzer`](../app/perception/gemini_analyzer.py#L36) handles image ingestion and feature extraction.

#### 1. Lazy Initialization
The analyzer does not connect to Gemini on Python import. Connection occurs only when [`_get_client()`](../app/perception/gemini_analyzer.py#L66) is called during an actual analysis request. This ensures test suites and offline scripts can import the perception modules without an active API key.

#### 2. Strict Structured Output (Pydantic)
Rather than asking Gemini for unstructured prose and attempting regex extraction, the analyzer leverages Gemini's native JSON Schema mode:

```python
# app/perception/gemini_analyzer.py lines 133-137
config = types.GenerateContentConfig(
    response_mime_type="application/json",
    response_schema=RawFrameAnalysis,
    system_instruction=system_instruction,
)
```

The schema is defined in [`app/perception/schemas.py`](../app/perception/schemas.py):
- [`RawFrameAnalysis`](../app/perception/schemas.py#L69):
  - `caption`: Comprehensive 1–3 sentence factual description of visible scene.
  - `detections`: List of [`RawDetection`](../app/perception/schemas.py#L52) objects.
- [`RawDetection`](../app/perception/schemas.py#L52):
  - `object_type`: Enum [`ObjectType`](../app/perception/schemas.py#L9) (`person`, `vehicle`, `animal`, `other`, `unknown`).
  - `color`: Optional string descriptor.
  - `activity`: Enum [`ObjectActivity`](../app/perception/schemas.py#L19) (`standing`, `walking`, `entering`, `exiting`, `inside`, `moving`, `parked`, `unknown`).
  - `confidence`: Float strictly between `0.0` and `1.0`.
  - `visual_evidence`: Concise text string describing visible visual features (e.g. *"white pickup truck near open fence"*).

#### 3. Image-Scoped Detection IDs
A critical architectural boundary:
```python
# app/perception/gemini_analyzer.py lines 159-163
detections: list[Detection] = []
for index, det in enumerate(raw_analysis.detections, start=1):
    detection_copy = det.model_copy()
    detection_copy.detection_id = f"det_{index}"
    detections.append(detection_copy)
```
Detections in a frame are numbered `det_1`, `det_2`, ... within that frame analysis. They are **never** given persistent track IDs (like `person_01`). When written to SQLite in [`app/repository.py#L437`](../app/repository.py#L437), detection primary keys are prefixed with the analysis ID (e.g. `VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1`) to guarantee global uniqueness.

#### 4. Perception Prompting and Conservative Activity Rules
The system prompt in [`app/perception/prompts.py`](../app/perception/prompts.py) enforces conservative reasoning:
- **Still-Frame Limitation:** A still frame cannot establish direction of travel, continuous speed, or intent.
- **Activity Rules:**
  - `activity="entering"` requires visible physical threshold crossing.
  - A person standing near a gate without stride posture must be classified as `activity="standing"`, not `entering`.
  - Ambiguous vehicles must use `activity="unknown"` or `parked`.
- **Prompt Versioning:** Defined as `PROMPT_VERSION = "1.0.1"`. The prompt version forms part of the persistent cache key, ensuring prompt updates automatically invalidate stale cached analyses.

---

## 3. Conversational Agent Model Factory

### Implementation: `get_agent_model`

The factory function [`get_agent_model`](../app/agent/model.py#L11) initializes the conversational chat model for the LangGraph workflow:

```python
# app/agent/model.py lines 11-44
def get_agent_model(
    model_name: str | None = None,
    api_key: str | None = None,
    temperature: float | None = None,
) -> ChatGoogleGenerativeAI:
```

### Key Guarantees:
1. **Dedicated Model Resolution:**
   Reads `GEMINI_AGENT_MODEL`, falling back to `DEFAULT_AGENT_MODEL = "gemini-3.5-flash-lite"`. It will **never** silently fall back to `GEMINI_MODEL`.
2. **Safe Credential Handling:**
   Validates that `GEMINI_API_KEY` is present and non-empty. Never prints or includes the key string in exceptions or logs.
3. **Temperature Configuration:**
   Models in the `gemini-3.5-flash-lite` family use fixed sampling defaults. Passing `temperature=0.0` causes LangChain to emit a noisy `UserWarning`. Therefore, `get_agent_model` leaves `temperature=None` by default and only includes `"temperature"` in kwargs if explicitly passed by the caller.

---

## 4. Environment Variables Reference

Configure these variables in your local `.env` file (see [`.env.example`](../.env.example)):

```bash
# Required: Google Gemini API Key
GEMINI_API_KEY=your_actual_api_key_here

# Optional: Vision Model override (used by scripts/analyze_images.py)
# Default if unset: gemini-3.5-flash-lite
GEMINI_MODEL=gemini-3.5-flash-lite

# Optional: Conversational Agent Model override (used by scripts/run_agent.py)
# Default if unset: gemini-3.5-flash-lite
GEMINI_AGENT_MODEL=gemini-3.5-flash-lite
```

> [!NOTE]
> During development, `gemini-3.8-flash` was evaluated. However, due to intermittent 503 service availability during testing, `gemini-3.5-flash-lite` was selected and verified as the stable default for both vision perception and conversational reasoning.

---

## 5. Verification and Testing

Offline unit tests in [`tests/test_vision.py`](../tests/test_vision.py) and [`tests/test_agent.py`](../tests/test_agent.py) verify model behaviors without incurring API costs:

| Component | Test Name | File | What is Verified |
|---|---|---|---|
| `GeminiVisionAnalyzer` | `test_missing_api_key_raises_informative_error` | [`tests/test_vision.py`](../tests/test_vision.py) | Confirms clear error message when `GEMINI_API_KEY` is missing. |
| `GeminiVisionAnalyzer` | `test_unsupported_image_format_raises_error` | [`tests/test_vision.py`](../tests/test_vision.py) | Confirms rejection of non-image file extensions. |
| `GeminiVisionAnalyzer` | `test_analyze_image_with_mocked_gemini` | [`tests/test_vision.py`](../tests/test_vision.py) | Confirms structured Pydantic parsing with mocked Gemini response. |
| Model Factory | `test_model_factory_no_temperature_by_default` | [`tests/test_agent.py#L464`](../tests/test_agent.py#L464) | Verifies `temperature` is omitted from kwargs by default (Issue 4 fix). |
| Model Factory | `test_model_factory_passes_temperature_when_explicitly_set` | [`tests/test_agent.py#L485`](../tests/test_agent.py#L485) | Verifies `temperature` is forwarded when explicitly requested. |

---

## Related Documentation

- [Tools and Data Sources](./TOOLS_AND_DATA_SOURCES.md) — Explains the read-only database tools that query VLM records.
- [Agent Execution Flow](./AGENT_EXECUTION_FLOW.md) — Explains how the chat model interacts with `ToolNode` in the LangGraph graph.
- [Bug Fixes and Changelog](./BUG_FIXES_AND_CHANGELOG.md) — Details the temperature warning fix and VLM deduplication.

