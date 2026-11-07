"""Offline unit and integration tests for the LangGraph Analyst Agent.

Uses mocked models, fake tool executions, and temporary SQLite databases.
Guarantees ZERO live API calls during automated testing.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from app.agent.checkpointer import get_sqlite_checkpointer
from app.agent.graph import create_analyst_agent
from app.agent.state import AgentState, MAX_TOOL_ITERATIONS, merge_evidence, append_errors
from app.agent.tools import (
    ALL_TOOLS,
    get_alerts,
    get_database_summary,
    get_mission_context,
    get_object_history,
    search_frames,
    search_ground_truth_observations,
    search_vlm_detections,
)
from app.database import initialize_database
from app.ingestion import ingest_mission
from app.repository import insert_vlm_analysis
from app.rules import detect_loitering


class AnalystAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_agent_surveillance.db"
        self.checkpoint_path = Path(self.temp_dir.name) / "test_agent_checkpoints.sqlite"
        self.active_checkpointers: list[SqliteSaver] = []

        # Initialize mock surveillance database
        initialize_database(self.db_path)
        demo_path = Path(__file__).resolve().parents[1] / "data" / "scenarios" / "demo_mission.json"
        demo_data = json.loads(demo_path.read_text(encoding="utf-8"))
        ingest_mission(demo_data, self.db_path)
        detect_loitering("MISSION-001", self.db_path)

        # Insert dual-version VLM test data to verify deduplication
        self._populate_test_vlm_analyses()

    def tearDown(self) -> None:
        for cp in self.active_checkpointers:
            try:
                if hasattr(cp, "conn") and cp.conn:
                    cp.conn.close()
            except Exception:
                pass
        self.active_checkpointers.clear()
        self.temp_dir.cleanup()

    def _get_checkpointer(self) -> SqliteSaver:
        cp = get_sqlite_checkpointer(db_path=self.checkpoint_path)
        self.active_checkpointers.append(cp)
        return cp

    def _populate_test_vlm_analyses(self) -> None:
        # Prompt version 1.0.0 (5 detections)
        analysis_v1 = {
            "image_name": "car_entering_gate.png",
            "image_path": "data/frames/car_entering_gate.png",
            "image_hash": "dummyhash123456789",
            "caption": "Gate scene v1",
            "model_name": "gemini-3.5-flash-lite",
            "prompt_version": "1.0.0",
            "status": "success",
            "processed_at": "2026-11-05T10:00:00+00:00",
        }
        dets_v1 = [
            {"object_type": "vehicle", "activity": "entering", "confidence": 0.95, "visual_evidence": f"Car v1 #{i}"}
            for i in range(1, 6)
        ]
        insert_vlm_analysis(analysis_v1, dets_v1, db_path=self.db_path)

        # Prompt version 1.0.1 (8 detections, processed later)
        analysis_v2 = {
            "image_name": "car_entering_gate.png",
            "image_path": "data/frames/car_entering_gate.png",
            "image_hash": "dummyhash123456789",
            "caption": "Gate scene v2",
            "model_name": "gemini-3.5-flash-lite",
            "prompt_version": "1.0.1",
            "status": "success",
            "processed_at": "2026-11-06T10:00:00+00:00",
        }
        dets_v2 = [
            {"object_type": "vehicle", "activity": "parked", "confidence": 0.9, "visual_evidence": f"Car v2 #{i}"}
            for i in range(1, 9)
        ]
        insert_vlm_analysis(analysis_v2, dets_v2, db_path=self.db_path)

    # -------------------------------------------------------------------------
    # 1. State & Reducer Tests
    # -------------------------------------------------------------------------

    def test_evidence_reducer_merging_and_deduplication(self) -> None:
        """Verify merge_evidence combines sets without losing items or creating duplicates."""
        e1 = {"frame_ids": ["FRAME-001", "FRAME-002"], "track_ids": ["p1"]}
        e2 = {"frame_ids": ["FRAME-002", "FRAME-003"], "alert_ids": ["A1"]}

        merged = merge_evidence(e1, e2)
        self.assertEqual(merged["frame_ids"], ["FRAME-001", "FRAME-002", "FRAME-003"])
        self.assertEqual(merged["track_ids"], ["p1"])
        self.assertEqual(merged["alert_ids"], ["A1"])
        self.assertEqual(merged["analysis_ids"], [])

    def test_errors_reducer(self) -> None:
        """Verify errors reducer accumulates unique error messages."""
        errs = append_errors(["err1"], "err2")
        errs = append_errors(errs, ["err2", "err3"])
        self.assertEqual(errs, ["err1", "err2", "err3"])

    # -------------------------------------------------------------------------
    # 2. Tool Contract & Retrieval Tests
    # -------------------------------------------------------------------------

    def test_get_mission_context_requires_mission_id(self) -> None:
        res = get_mission_context.invoke({"mission_id": ""})
        self.assertIn("error", res)

    def test_get_mission_context_returns_correct_evidence(self) -> None:
        # Patch default DB to point to test DB
        with unittest.mock.patch("app.context.manager.DEFAULT_DB_PATH", self.db_path):
            res = get_mission_context.invoke({"mission_id": "MISSION-001"})
            self.assertIn("data", res)
            self.assertEqual(res["data"]["track_count"], 3)
            self.assertEqual(res["data"]["alerts_count"], 1)
            prov = res["evidence_provenance"]
            self.assertEqual(prov["source_type"], "ground_truth")
            self.assertIn("FRAME-001", prov["frame_ids"])
            self.assertIn("person_01", prov["track_ids"])

    def test_get_object_history_retrieves_person_01(self) -> None:
        with unittest.mock.patch("app.context.manager.DEFAULT_DB_PATH", self.db_path):
            res = get_object_history.invoke({"mission_id": "MISSION-001", "track_id": "person_01"})
            data = res["data"]
            self.assertIsNotNone(data)
            self.assertEqual(data["track_id"], "person_01")
            self.assertEqual(data["observation_count"], 4)
            self.assertEqual(len(data["episodes"]), 2)
            self.assertEqual(data["episodes"][0]["duration_seconds"], 60.0)

    def test_get_alerts_retrieves_loitering_alert(self) -> None:
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = get_alerts.invoke({"mission_id": "MISSION-001"})
            alerts = res["data"]
            self.assertEqual(len(alerts), 1)
            self.assertEqual(alerts[0]["event_type"], "loitering")
            self.assertEqual(alerts[0]["track_id"], "person_01")
            self.assertIn("FRAME-001", res["evidence_provenance"]["frame_ids"])

    def test_search_ground_truth_observations_filtering(self) -> None:
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_ground_truth_observations.invoke({
                "mission_id": "MISSION-001",
                "object_type": "vehicle",
                "activity": "entering",
            })
            data = res["data"]
            self.assertEqual(len(data), 2)  # FRAME-005 and FRAME-009
            self.assertEqual(res["evidence_provenance"]["track_ids"], ["vehicle_01"])

    def test_search_vlm_detections_latest_only_deduplication(self) -> None:
        """Verify default call returns 8 deduplicated detections (from v1.0.1) instead of 13.

        Note: 'latest_only' parameter was intentionally removed so the LLM cannot bypass
        deduplication. This test passes no arguments and verifies always-on deduplication.
        """
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({})
            self.assertEqual(res["count"], 8)
            self.assertTrue(res["deduplicated_by_latest"])
            # All returned detections must come from the latest analysis (v1.0.1)
            for d in res["data"]:
                self.assertEqual(d["prompt_version"], "1.0.1")

    def test_search_vlm_detections_historical_prompt_inspection(self) -> None:
        """Verify explicitly passing prompt_version='1.0.0' returns the 5 original detections."""
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({"prompt_version": "1.0.0"})
            self.assertEqual(res["count"], 5)
            for d in res["data"]:
                self.assertEqual(d["prompt_version"], "1.0.0")

    def test_search_frames_filtering(self) -> None:
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_frames.invoke({"mission_id": "MISSION-001", "zone": "main_gate"})
            self.assertGreaterEqual(res["count"], 4)
            self.assertIn("FRAME-001", res["evidence_provenance"]["frame_ids"])

    def test_get_database_summary_returns_both_layers(self) -> None:
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = get_database_summary.invoke({})
            gt = res["data"]["ground_truth_layer"]
            vlm = res["data"]["vlm_perception_layer"]
            self.assertEqual(gt["missions"], 1)
            self.assertEqual(gt["frames"], 12)
            self.assertEqual(gt["alerts"], 1)
            self.assertEqual(vlm["successful_analyses"], 2)
            self.assertEqual(vlm["total_detections"], 13)

    # -------------------------------------------------------------------------
    # 3. Graph Assembly, Execution, and Evidence Validation Tests
    # -------------------------------------------------------------------------

    def test_graph_executes_tool_and_collects_evidence(self) -> None:
        """Mock model requesting get_alerts, then verifying collect_tool_evidence extracts provenance."""
        # Step 1: Model issues a tool call for get_alerts
        mock_model = MagicMock()
        mock_tool_call = {
            "name": "get_alerts",
            "args": {"mission_id": "MISSION-001"},
            "id": "call_123",
            "type": "tool_call",
        }
        msg1 = AIMessage(content="", tool_calls=[mock_tool_call])
        # Step 2: On next call, model provides grounded final answer
        msg2 = AIMessage(content="A loitering incident occurred in [FRAME-001] involving person_01.")
        mock_model.invoke.side_effect = [msg1, msg2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)

            config = {"configurable": {"thread_id": "test-thread-01"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Any alerts?")]},
                config=config,
            )

            # Check that evidence was collected into registry
            evidence = result.get("evidence_refs", {})
            self.assertIn("FRAME-001", evidence.get("frame_ids", []))
            self.assertIn("person_01", evidence.get("track_ids", []))
            # Model response should have passed through without grounding warnings
            last_msg = result["messages"][-1]
            self.assertNotIn("Grounding Warning", last_msg.content)

    def test_final_guard_flags_hallucinated_citations(self) -> None:
        """Verify final_guard_node appends warning when model cites unverified identifiers."""
        mock_model = MagicMock()
        # Model returns answer citing FRAME-999 which was never retrieved
        hallucinated_msg = AIMessage(content="A person was seen trespassing at [FRAME-999].")
        mock_model.invoke.return_value = hallucinated_msg

        checkpointer = self._get_checkpointer()
        agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)

        config = {"configurable": {"thread_id": "test-thread-hallucinate"}}
        result = agent.invoke(
            {"messages": [HumanMessage(content="What happened?")]},
            config=config,
        )

        last_msg = result["messages"][-1]
        self.assertIn("Deterministic Grounding Audit", last_msg.content)
        self.assertIn("FRAME-999", last_msg.content)
        self.assertIn("Unverified citations detected: ['FRAME-999']", result.get("errors", []))

    def test_max_tool_iterations_terminates_loop(self) -> None:
        """Verify workflow halts when iteration_count reaches MAX_TOOL_ITERATIONS (5)."""
        mock_model = MagicMock()
        # Infinite tool call loop
        infinite_tool_call = {
            "name": "get_database_summary",
            "args": {},
            "id": "loop_call",
            "type": "tool_call",
        }
        mock_model.invoke.side_effect = [
            AIMessage(content="", tool_calls=[infinite_tool_call]),
            AIMessage(content="", tool_calls=[infinite_tool_call]),
            AIMessage(content="", tool_calls=[infinite_tool_call]),
            AIMessage(content="", tool_calls=[infinite_tool_call]),
            AIMessage(content="", tool_calls=[infinite_tool_call]),
            AIMessage(content="Final stop"),
        ]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)

            config = {"configurable": {"thread_id": "test-thread-loop"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Keep looping")]},
                config=config,
            )

            self.assertEqual(result["iteration_count"], MAX_TOOL_ITERATIONS)
            last_msg = result["messages"][-1]
            self.assertIn("maximum allowable investigation rounds", last_msg.content)

    def test_thread_conversation_persistence_and_isolation(self) -> None:
        """Verify separate thread_ids maintain independent, isolated message histories across calls."""
        mock_model = MagicMock()
        mock_model.invoke.side_effect = [
            AIMessage(content="Answer for Thread A Turn 1"),
            AIMessage(content="Answer for Thread B Turn 1"),
            AIMessage(content="Answer for Thread A Turn 2"),
        ]

        checkpointer = self._get_checkpointer()
        agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)

        # Thread A Turn 1
        cfg_a = {"configurable": {"thread_id": "thread-A"}}
        res_a1 = agent.invoke({"messages": [HumanMessage(content="Question A1")]}, config=cfg_a)
        self.assertEqual(res_a1["messages"][-1].content, "Answer for Thread A Turn 1")

        # Thread B Turn 1
        cfg_b = {"configurable": {"thread_id": "thread-B"}}
        res_b1 = agent.invoke({"messages": [HumanMessage(content="Question B1")]}, config=cfg_b)
        self.assertEqual(res_b1["messages"][-1].content, "Answer for Thread B Turn 1")

        # Thread A Turn 2 - check message history accumulated in Thread A
        res_a2 = agent.invoke({"messages": [HumanMessage(content="Question A2")]}, config=cfg_a)
        self.assertEqual(res_a2["messages"][-1].content, "Answer for Thread A Turn 2")

        # Verify Thread A has 4 conversational turns (System message + 2 Human + 2 AI)
        thread_a_contents = [m.content for m in res_a2["messages"]]
        self.assertIn("Question A1", thread_a_contents)
        self.assertIn("Answer for Thread A Turn 1", thread_a_contents)
        self.assertIn("Question A2", thread_a_contents)
        self.assertNotIn("Question B1", thread_a_contents)


    # -------------------------------------------------------------------------
    # 4. Issue-1 Regression: VLM Deduplication — LLM cannot bypass latest_only
    # -------------------------------------------------------------------------

    def test_search_vlm_detections_no_latest_only_parameter(self) -> None:
        """Issue 1 — Verify that the 'latest_only' parameter has been removed from the tool.

        The LLM must NOT be able to pass 'latest_only=False' to bypass deduplication.
        Always-on deduplication is enforced at the tool implementation level.
        """
        import inspect
        sig = inspect.signature(search_vlm_detections.func)
        self.assertNotIn(
            "latest_only",
            sig.parameters,
            "The 'latest_only' parameter must be absent — removing it prevents the LLM from "
            "bypassing deduplication.",
        )

    def test_search_vlm_detections_default_returns_latest_only(self) -> None:
        """Issue 1 — Verify default invocation (no args) always returns latest 8 detections, not 13.

        With two analyses stored (v1.0.0=5 dets, v1.0.1=8 dets), the default call must
        return only the 8 from the later analysis without any argument to trigger it.
        """
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({})
            self.assertEqual(res["count"], 8, "Default call must return 8 (v1.0.1 only), not 13.")
            self.assertTrue(res["deduplicated_by_latest"], "deduplicated_by_latest must be True when no prompt_version filter given.")
            for d in res["data"]:
                self.assertEqual(d["prompt_version"], "1.0.1", "All returned detections must be from v1.0.1.")

    def test_search_vlm_detections_with_explicit_prompt_version_returns_historical(self) -> None:
        """Issue 1 — Verify prompt_version='1.0.0' bypasses deduplication and returns 5 historical detections.

        Historical analysis versions are accessible only through an explicit prompt_version argument.
        """
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({"prompt_version": "1.0.0"})
            self.assertEqual(res["count"], 5, "Explicit prompt_version='1.0.0' must return 5 historical detections.")
            self.assertFalse(res["deduplicated_by_latest"], "deduplicated_by_latest must be False when prompt_version is explicit.")
            for d in res["data"]:
                self.assertEqual(d["prompt_version"], "1.0.0")

    # -------------------------------------------------------------------------
    # 5. Issue-2 Regression: Evidence Validation — Composite VLM Detection IDs
    # -------------------------------------------------------------------------

    def test_final_guard_passes_genuine_vlm_detection_citations(self) -> None:
        """Issue 2 — Verify composite detection IDs (VLM-...:det_N) pass grounding validation.

        When the model cites a detection ID like 'VLM-25147a09d894-gemini-3.5-flash-lite-1.0.1:det_1'
        that was actually returned by a tool, final_guard_node must NOT flag it as unverified.

        Graph execution order: analyst_node → tool_node → collect_tool_evidence_node → analyst_node.
        collect_tool_evidence_node reads the trailing ToolMessages (before the final AIMessage).
        This test reproduces the exact state at the point final_guard_node is invoked.
        """
        from app.agent.graph import collect_tool_evidence_node, final_guard_node
        from app.agent.state import AgentState
        import json as _json

        fake_det_id = "VLM-aabbccddeeff-gemini-3.5-flash-lite-1.0.1:det_1"
        fake_analysis_id = "VLM-aabbccddeeff-gemini-3.5-flash-lite-1.0.1"

        tool_result = {
            "count": 1,
            "data": [{"detection_id": fake_det_id, "object_type": "vehicle"}],
            "evidence_provenance": {
                "source_type": "gemini_vlm",
                "frame_ids": [],
                "track_ids": [],
                "alert_ids": [],
                "analysis_ids": [fake_analysis_id],
                "detection_ids": [fake_det_id],
            },
        }
        tool_msg = ToolMessage(content=_json.dumps(tool_result), tool_call_id="tc1")

        # Step 1: Simulate state AFTER tool_node, BEFORE final analyst response
        # (collect_tool_evidence_node reads trailing ToolMessages — no AIMessage yet)
        evidence_state: AgentState = {
            "messages": [tool_msg],
            "iteration_count": 1,
            "mission_id": None,
            "evidence_refs": {},
            "errors": [],
        }
        evidence_update = collect_tool_evidence_node(evidence_state)
        collected_refs = evidence_update["evidence_refs"]

        # Verify the collection actually worked
        self.assertIn(
            fake_det_id,
            collected_refs.get("detection_ids", []),
            "collect_tool_evidence_node must extract composite detection IDs from ToolMessage provenance.",
        )

        # Step 2: Simulate state AT final_guard_node — the analyst has now produced a final answer
        ai_response = AIMessage(
            content=f"A white truck was detected [det: {fake_det_id}]."
        )
        guard_state: AgentState = {
            "messages": [tool_msg, ai_response],
            "iteration_count": 2,
            "mission_id": None,
            "evidence_refs": collected_refs,  # Populated by collect_tool_evidence_node
            "errors": [],
        }

        guard_update = final_guard_node(guard_state)

        # If no unverified citations, final_guard_node returns {} (no new messages appended)
        new_messages = guard_update.get("messages", [])
        for msg in new_messages:
            self.assertNotIn(
                "Deterministic Grounding Audit",
                msg.content,
                f"Genuine detection ID '{fake_det_id}' must NOT be flagged as unverified.",
            )

    def test_final_guard_flags_fabricated_vlm_detection_id(self) -> None:
        """Issue 2 — Verify hallucinated/fabricated composite detection IDs are flagged by guard.

        A detection ID that was never returned by any tool call must be caught and flagged.
        """
        from app.agent.graph import final_guard_node
        from app.agent.state import AgentState

        fabricated_id = "VLM-000000000000-gemini-fake-1.9.9:det_99"
        ai_response = AIMessage(
            content=f"The suspect vehicle was identified [det: {fabricated_id}]."
        )
        state: AgentState = {
            "messages": [ai_response],
            "iteration_count": 1,
            "mission_id": None,
            "evidence_refs": {
                "frame_ids": [],
                "track_ids": [],
                "alert_ids": [],
                "analysis_ids": [],
                "detection_ids": [],  # Empty — fabricated ID was never registered
            },
            "errors": [],
        }

        guard_update = final_guard_node(state)
        new_messages = guard_update.get("messages", [])
        self.assertTrue(len(new_messages) > 0, "Guard must emit a message when unverified citations are found.")
        self.assertIn(
            "Deterministic Grounding Audit",
            new_messages[-1].content,
            "Guard must append a Deterministic Grounding Audit warning for fabricated IDs.",
        )
        self.assertIn(fabricated_id, new_messages[-1].content)

    # -------------------------------------------------------------------------
    # 6. Issue-3 Regression: Negative Query Precision — Mission-NULL VLM Images
    # -------------------------------------------------------------------------

    def test_vlm_detections_without_mission_id_returns_results(self) -> None:
        """Issue 3 — Verify VLM detections are accessible without supplying mission_id.

        Downloaded frame images have NULL mission_id in the database. Tools must return
        results when no mission_id filter is applied.
        """
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({})
            self.assertGreater(res["count"], 0, "VLM detections must be accessible without mission_id filter.")

    def test_vlm_detections_with_wrong_mission_returns_empty(self) -> None:
        """Issue 3 — Verify filtering by mission_id='MISSION-001' returns 0 VLM detections.

        Downloaded surveillance images have NULL mission_id — they are NOT linked to MISSION-001.
        A tool call with mission_id='MISSION-001' must return 0, not incorrectly attribute VLM
        results to the simulated mission.
        """
        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            res = search_vlm_detections.invoke({"mission_id": "MISSION-001"})
            self.assertEqual(
                res["count"],
                0,
                "VLM detections stored with NULL mission_id must NOT appear when filtering by 'MISSION-001'.",
            )

    # -------------------------------------------------------------------------
    # 7. Issue-4 Regression: Temperature Warning — model.py does not set temperature by default
    # -------------------------------------------------------------------------

    def test_model_factory_no_temperature_by_default(self) -> None:
        """Issue 4 — Verify get_agent_model does not pass temperature kwarg when called without it.

        'gemini-3.5-flash-lite' has fixed sampling defaults; explicitly setting temperature=0.0
        causes a UserWarning. The factory must not include temperature in kwargs unless explicitly
        provided by the caller.
        """
        with unittest.mock.patch("app.agent.model.ChatGoogleGenerativeAI") as mock_cls:
            mock_cls.return_value = MagicMock()
            import os
            # Temporarily inject a fake API key so the factory does not raise ValueError
            original_key = os.environ.get("GEMINI_API_KEY", "")
            os.environ["GEMINI_API_KEY"] = "fake-key-for-test"
            try:
                # Import fresh to pick up patched ChatGoogleGenerativeAI
                from app.agent.model import get_agent_model
                get_agent_model()
                call_kwargs = mock_cls.call_args[1]
                self.assertNotIn(
                    "temperature",
                    call_kwargs,
                    "get_agent_model must NOT pass 'temperature' by default to avoid UserWarning on fixed-sampling models.",
                )
            finally:
                os.environ["GEMINI_API_KEY"] = original_key

    def test_model_factory_passes_temperature_when_explicitly_set(self) -> None:
        """Issue 4 — Verify get_agent_model correctly passes temperature when the caller provides it.

        When temperature is explicitly supplied (e.g. for testing or non-lite models),
        the factory must include it in the ChatGoogleGenerativeAI constructor kwargs.
        """
        with unittest.mock.patch("app.agent.model.ChatGoogleGenerativeAI") as mock_cls:
            mock_cls.return_value = MagicMock()
            import os
            original_key = os.environ.get("GEMINI_API_KEY", "")
            os.environ["GEMINI_API_KEY"] = "fake-key-for-test"
            try:
                from app.agent.model import get_agent_model
                get_agent_model(temperature=0.2)
                call_kwargs = mock_cls.call_args[1]
                self.assertIn("temperature", call_kwargs)
                self.assertAlmostEqual(call_kwargs["temperature"], 0.2)
            finally:
                os.environ["GEMINI_API_KEY"] = original_key


    # -------------------------------------------------------------------------
    # 8. Security Recommendations: Evidence-Based Actions for Incidents
    # -------------------------------------------------------------------------

    def test_system_prompt_includes_evidence_based_recommendations(self) -> None:
        """Verify SYSTEM_PROMPT contains guidelines for evidence-based security recommendations."""
        from app.agent.prompts import SYSTEM_PROMPT
        self.assertIn("5. Evidence-Based Security Recommendations:", SYSTEM_PROMPT)
        self.assertIn("Loitering Incidents", SYSTEM_PROMPT)
        self.assertIn("Repeated Vehicle Entries", SYSTEM_PROMPT)
        self.assertIn("Clear Separation of Observed Facts vs. Recommendations", SYSTEM_PROMPT)
        self.assertIn("do NOT fabricate recommendations", SYSTEM_PROMPT)

    def test_loitering_alert_produces_appropriate_recommendation(self) -> None:
        """Verify a loitering alert produces an evidence-grounded recommendation with verified citations."""
        mock_model = MagicMock()
        tool_call = {
            "name": "get_alerts",
            "args": {"mission_id": "MISSION-001"},
            "id": "tc_alert_rec",
            "type": "tool_call",
        }
        step1_msg = AIMessage(content="", tool_calls=[tool_call])
        step2_msg = AIMessage(
            content=(
                "### Observed Incident\n"
                "A loitering alert was triggered for [track_id: person_01] in zone main_gate "
                "spanning [FRAME-001], [FRAME-002], and [FRAME-003] with 60s duration "
                "[alert: MISSION-001|loitering|person_01|main_gate|2026-11-06T00:00:00+05:30].\n\n"
                "### Recommended Security Actions\n"
                "1. Review video footage for frames [FRAME-001], [FRAME-002], and [FRAME-003] to evaluate person_01's activity.\n"
                "2. Cross-reference access control and badge logs to verify if person_01 had authorization to remain stationary at main_gate.\n"
                "3. Notify on-site property security personnel for physical verification if authorization cannot be confirmed."
            )
        )
        mock_model.invoke.side_effect = [step1_msg, step2_msg]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-rec-loitering"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="What happened at the main gate and what do you recommend?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("Recommended Security Actions", last_msg.content)
            self.assertIn("Review video footage", last_msg.content)
            self.assertIn("Cross-reference access control", last_msg.content)
            self.assertIn("Notify on-site property security", last_msg.content)
            # All cited frames and alerts are genuine, so no warning should be appended
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    def test_repeated_vehicle_entries_produce_appropriate_recommendation(self) -> None:
        """Verify repeated vehicle entries produce an appropriate security recommendation."""
        mock_model = MagicMock()
        tool_call = {
            "name": "search_ground_truth_observations",
            "args": {"mission_id": "MISSION-001", "object_type": "vehicle", "activity": "entering"},
            "id": "tc_veh_rec",
            "type": "tool_call",
        }
        step1_msg = AIMessage(content="", tool_calls=[tool_call])
        step2_msg = AIMessage(
            content=(
                "### Observed Activity\n"
                "Track [track_id: vehicle_01] was observed entering the facility twice at the main gate: "
                "first at 12:00:00 in [FRAME-005] and again at 14:00:00 in [FRAME-009].\n\n"
                "### Recommended Security Actions\n"
                "1. Inspect delivery and visitor schedules to confirm whether vehicle_01 had expected business at both 12:00:00 and 14:00:00.\n"
                "2. Check gate access logs and vehicle registration records for valid entry clearance.\n"
                "3. Recommend human guard verification at the entrance for any subsequent unscheduled re-entry."
            )
        )
        mock_model.invoke.side_effect = [step1_msg, step2_msg]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-rec-vehicle"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Were there repeated vehicle entries, and what should security do?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("Recommended Security Actions", last_msg.content)
            self.assertIn("Inspect delivery and visitor schedules", last_msg.content)
            self.assertIn("human guard verification", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    def test_recommendation_with_unsupported_citation_is_flagged(self) -> None:
        """Verify that if a recommendation cites an unverified frame ID, it is flagged by final_guard_node."""
        mock_model = MagicMock()
        tool_call = {
            "name": "get_alerts",
            "args": {"mission_id": "MISSION-001"},
            "id": "tc_halluc_rec",
            "type": "tool_call",
        }
        step1_msg = AIMessage(content="", tool_calls=[tool_call])
        # Model hallucinates FRAME-999 in its recommendation
        step2_msg = AIMessage(
            content=(
                "A loitering alert occurred in [FRAME-001].\n"
                "Recommendation: Please review footage in unverified [FRAME-999] immediately."
            )
        )
        mock_model.invoke.side_effect = [step1_msg, step2_msg]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-rec-halluc"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Any recommendations?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("Deterministic Grounding Audit", last_msg.content)
            self.assertIn("FRAME-999", last_msg.content)

    def test_no_incident_query_does_not_fabricate_recommendation(self) -> None:
        """Verify that queries with no matching incident do not invent incidents or recommendations."""
        mock_model = MagicMock()
        tool_call = {
            "name": "search_ground_truth_observations",
            "args": {"mission_id": "MISSION-001", "object_type": "bus"},
            "id": "tc_no_inc",
            "type": "tool_call",
        }
        step1_msg = AIMessage(content="", tool_calls=[tool_call])
        step2_msg = AIMessage(
            content=(
                "No records for a bus were found in the MISSION-001 surveillance database. "
                "Because no incident or vehicle of this type was observed, no security action "
                "or dispatch recommendation is required."
            )
        )
        mock_model.invoke.side_effect = [step1_msg, step2_msg]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-rec-no-incident"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Was a bus seen and what should we do?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("No records for a bus were found", last_msg.content)
            self.assertIn("no security action or dispatch recommendation is required", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    # -------------------------------------------------------------------------
    # 9. End-to-End Operational Scenarios (FlytBase Final Functional Validation)
    # -------------------------------------------------------------------------

    def test_scenario_1_vehicle_identification(self) -> None:
        """Scenario 1: Vehicle identification.
        
        A blue vehicle appears near the gate. The agent retrieves the event via
        search_ground_truth_observations and reports its timestamp and location.
        """
        mock_model = MagicMock()
        tool_call = {
            "name": "search_ground_truth_observations",
            "args": {"mission_id": "MISSION-001", "object_type": "vehicle"},
            "id": "tc_s1_veh",
            "type": "tool_call",
        }
        step1 = AIMessage(content="", tool_calls=[tool_call])
        step2 = AIMessage(
            content=(
                "A blue vehicle [track_id: vehicle_01] was observed entering at the main gate "
                "([zone: main_gate]) at 2026-11-06T12:00:00+05:30 in [FRAME-005]."
            )
        )
        mock_model.invoke.side_effect = [step1, step2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-scenario-1"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Identify any vehicle near the gate.")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("vehicle_01", last_msg.content)
            self.assertIn("FRAME-005", last_msg.content)
            self.assertIn("main_gate", last_msg.content)
            self.assertIn("12:00:00", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    def test_scenario_2_repeated_vehicle_appearance(self) -> None:
        """Scenario 2: Repeated vehicle appearance.
        
        The same vehicle appears across multiple observations. The agent retrieves
        its lifecycle history and explains the sequence (entering, inside, exiting, re-entering).
        """
        mock_model = MagicMock()
        tool_call = {
            "name": "get_object_history",
            "args": {"mission_id": "MISSION-001", "track_id": "vehicle_01"},
            "id": "tc_s2_rep",
            "type": "tool_call",
        }
        step1 = AIMessage(content="", tool_calls=[tool_call])
        step2 = AIMessage(
            content=(
                "Vehicle [track_id: vehicle_01] had four separate appearances at the main gate:\n"
                "- Entering at 12:00:00 in [FRAME-005]\n"
                "- Inside at 12:00:30 in [FRAME-006]\n"
                "- Exiting at 12:02:00 in [FRAME-007]\n"
                "- Re-entering at 12:15:00 in [FRAME-009]\n"
                "The records demonstrate repeated appearances rather than continuous uninterrupted tracking."
            )
        )
        mock_model.invoke.side_effect = [step1, step2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-scenario-2"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Explain the repeated appearances of vehicle_01.")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("FRAME-005", last_msg.content)
            self.assertIn("FRAME-007", last_msg.content)
            self.assertIn("FRAME-009", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    def test_scenario_3_security_incident_loitering(self) -> None:
        """Scenario 3: Security incident.
        
        A person loiters near the main gate at midnight. The relevant alert is generated.
        The agent retrieves the alert and supporting observations.
        """
        mock_model = MagicMock()
        tool_call = {
            "name": "get_alerts",
            "args": {"mission_id": "MISSION-001"},
            "id": "tc_s3_alert",
            "type": "tool_call",
        }
        step1 = AIMessage(content="", tool_calls=[tool_call])
        step2 = AIMessage(
            content=(
                "A medium-severity loitering incident occurred at the main gate: "
                "[alert: MISSION-001|loitering|person_01|main_gate|2026-11-06T00:00:00+05:30]. "
                "Track [track_id: person_01] stood stationary for 60 seconds from 00:00:00 to 00:01:00 "
                "across frames [FRAME-001], [FRAME-002], and [FRAME-003]."
            )
        )
        mock_model.invoke.side_effect = [step1, step2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-scenario-3"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Were there any security incidents at midnight?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("loitering", last_msg.content)
            self.assertIn("FRAME-001", last_msg.content)
            self.assertIn("FRAME-002", last_msg.content)
            self.assertIn("FRAME-003", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)

    def test_scenario_4_followup_reasoning_multiturn(self) -> None:
        """Scenario 4: Follow-up reasoning across a multi-turn conversation.
        
        Turn 1: Ask which vehicles appeared.
        Turn 2: Follow up asking when that vehicle appeared.
        Turn 3: Ask where the person was detected.
        Verifies conversation history is preserved across turns in the same thread.
        """
        mock_model = MagicMock()
        # Turn 1: tool call to search vehicles, then answer
        tc1 = {"name": "search_ground_truth_observations", "args": {"mission_id": "MISSION-001", "object_type": "vehicle"}, "id": "tc1", "type": "tool_call"}
        t1_step1 = AIMessage(content="", tool_calls=[tc1])
        t1_step2 = AIMessage(content="Vehicle [track_id: vehicle_01] appeared at the main gate in [FRAME-005].")

        # Turn 2: direct answer referencing previous context
        t2_step1 = AIMessage(content="Vehicle [track_id: vehicle_01] appeared at 12:00:00 in [FRAME-005], 12:00:30 in [FRAME-006], 12:02:00 in [FRAME-007], and 12:15:00 in [FRAME-009].")

        # Turn 3: tool call to search person, then answer
        tc3 = {"name": "search_ground_truth_observations", "args": {"mission_id": "MISSION-001", "object_type": "person"}, "id": "tc3", "type": "tool_call"}
        t3_step1 = AIMessage(content="", tool_calls=[tc3])
        t3_step2 = AIMessage(content="Person [track_id: person_01] was detected in zone main_gate across [FRAME-001], [FRAME-002], [FRAME-003], and [FRAME-004].")

        mock_model.invoke.side_effect = [t1_step1, t1_step2, t2_step1, t3_step1, t3_step2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-scenario-4-thread"}}

            # Turn 1
            res1 = agent.invoke({"messages": [HumanMessage(content="Which vehicles appeared during the mission?")]}, config=config)
            self.assertIn("vehicle_01", res1["messages"][-1].content)

            # Turn 2 (uses context from Turn 1)
            res2 = agent.invoke({"messages": [HumanMessage(content="When did that vehicle appear?")]}, config=config)
            self.assertIn("12:00:00", res2["messages"][-1].content)

            # Turn 3
            res3 = agent.invoke({"messages": [HumanMessage(content="Where was the person detected?")]}, config=config)
            self.assertIn("main_gate", res3["messages"][-1].content)
            self.assertIn("FRAME-001", res3["messages"][-1].content)

            # Thread message count check: Human1 + AI1_tc + Tool1 + AI1 + Human2 + AI2 + Human3 + AI3_tc + Tool3 + AI3 + System
            all_human = [m.content for m in res3["messages"] if m.type == "human"]
            self.assertEqual(len(all_human), 3)

    def test_scenario_5_negative_evidence_reporting(self) -> None:
        """Scenario 5: Negative evidence.
        
        Ask about an event that does not exist (e.g. red motorcycle near garage).
        The agent searches, finds 0 records, and accurately reports no supporting evidence.
        """
        mock_model = MagicMock()
        tool_call = {
            "name": "search_ground_truth_observations",
            "args": {"mission_id": "MISSION-001", "object_type": "motorcycle"},
            "id": "tc_s5_neg",
            "type": "tool_call",
        }
        step1 = AIMessage(content="", tool_calls=[tool_call])
        step2 = AIMessage(
            content=(
                "Based on the surveillance database for MISSION-001, no motorcycle or delivery drone was observed. "
                "The search returned 0 matching records. No supporting evidence exists for this event."
            )
        )
        mock_model.invoke.side_effect = [step1, step2]

        with unittest.mock.patch("app.repository.DEFAULT_DB_PATH", self.db_path):
            checkpointer = self._get_checkpointer()
            agent = create_analyst_agent(custom_model=mock_model, checkpointer=checkpointer)
            config = {"configurable": {"thread_id": "test-scenario-5"}}
            result = agent.invoke(
                {"messages": [HumanMessage(content="Was a motorcycle observed near the garage?")]},
                config=config,
            )

            last_msg = result["messages"][-1]
            self.assertIn("no motorcycle", last_msg.content.lower())
            self.assertIn("0 matching records", last_msg.content)
            self.assertNotIn("Deterministic Grounding Audit", last_msg.content)


if __name__ == "__main__":
    unittest.main()
