import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from langgraph.graph import END

from app.core.chunking import ChildChunk
from app.schemas.l3_state import Fact, LayerState
from app.services.rag.l3 import build_graph, finalize, planner, planner_conditionality, retrieve


class AssessAndPlanTests(unittest.IsolatedAsyncioTestCase):
    async def test_bad_parent_label_does_not_discard_supported_evidence(self):
        previous = Fact(fact_id="f1", fact_description="previous finding", parent_id="P1")
        current = Fact(fact_id="f2", fact_description="current finding", parent_id="P2")
        unsupported = Fact(fact_id="f3", fact_description="unsupported finding", parent_id="P99")
        state = LayerState(
            query="question", structured_summary="", notebook_id="n", hop_count=2,
            facts=[previous], current_chunks=[ChildChunk(
                child_id="child", parent_id="P2", document_id="doc", notebook_id="n",
                content="evidence", source_type="pdf", source_name="source", source_identifier="file",
            )],
        )
        response = {
            "facts": [current.model_dump(), unsupported.model_dump()],
            "requirements": [],
            "is_satisfied": True,
            "queries": ["follow-up"],
        }
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response)))])
        with patch("app.services.rag.l3.client.chat.completions.create", new_callable=AsyncMock, return_value=completion):
            updates = await planner(state)
        self.assertEqual(updates["facts"], [current, previous])
        self.assertFalse(updates["is_satisfied"])
        self.assertTrue(updates["requirements"])
        self.assertEqual(planner_conditionality(state.model_copy(update=updates)), "retrieve")

    async def test_parent_labels_across_hops_and_finalization(self):
        first = ChildChunk.model_construct(child_id="a", parent_id="real-a", content="first")
        sibling = ChildChunk.model_construct(child_id="b", parent_id="real-a", content="sibling")
        second = ChildChunk.model_construct(child_id="c", parent_id="real-b", content="second")
        service = SimpleNamespace(
            retrieve_l1_chunks=AsyncMock(side_effect=[[first], [sibling], [second]]),
            get_ordered_children=Mock(return_value=[first, sibling, second]),
        )
        state = LayerState(
            query="question", structured_summary="", notebook_id="n",
            source_ids=["allowed"], current_queries=["first", "sibling"],
        )
        with patch("app.services.rag.l3.embed_queries", new_callable=AsyncMock, return_value=[[0.1], [0.2]]) as embed:
            state = state.model_copy(update=await retrieve(state, service))
        embed.assert_awaited_once_with(["first", "sibling"])
        self.assertEqual(
            [(call.kwargs["query"], call.kwargs["embedding"]) for call in service.retrieve_l1_chunks.await_args_list],
            [("first", [0.1]), ("sibling", [0.2])],
        )
        self.assertEqual([chunk.parent_id for chunk in state.current_chunks], ["P1", "P1"])
        self.assertEqual(first.parent_id, "real-a")

        state.current_queries = ["second"]
        with patch("app.services.rag.l3.embed_queries", new_callable=AsyncMock, return_value=[[0.3]]):
            state = state.model_copy(update=await retrieve(state, service))
        self.assertEqual(state.current_chunks[0].parent_id, "P2")
        self.assertEqual(state.parent_map, {"P1": "real-a", "P2": "real-b"})
        self.assertEqual(service.retrieve_l1_chunks.call_args.kwargs["seen_parent_ids"], ["real-a"])
        self.assertEqual(service.retrieve_l1_chunks.call_args.kwargs["source_ids"], ["allowed"])
        state.parent_map["P3"] = "unseen-parent"
        state.facts = [
            Fact(fact_id="f1", fact_description="first", parent_id="P1"),
            Fact(fact_id="f3", fact_description="unseen", parent_id="P3"),
            Fact(fact_id="f2", fact_description="second", parent_id="P2"),
        ]

        async def answer(**kwargs):
            self.assertEqual(kwargs["chunks"], [first, sibling, second])
            yield {"type": "done"}

        with patch("app.services.rag.l3.answer_l1", answer):
            self.assertEqual([event async for event in finalize(state, service)], [{"type": "done"}])
        service.get_ordered_children.assert_called_once_with(
            notebook_id="n", parent_ids=["real-a", "real-b"], limit=None, source_ids=["allowed"],
        )

    async def test_initial_planner_uses_combined_assessment(self):
        state = LayerState(query="question", structured_summary="summary", notebook_id="n")
        response = {"facts": [], "requirements": ["evidence"], "is_satisfied": False,
                    "queries": ["another search"]}
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response)))])
        with patch("app.services.rag.l3.client.chat.completions.create", new_callable=AsyncMock, return_value=completion) as call:
            updates = await planner(state)
        self.assertEqual(updates["current_queries"], ["question", "another search"])
        self.assertEqual(call.call_args.kwargs["response_format"]["json_schema"]["name"], "assessment_and_plan")

    async def test_assessment_routes_new_queries_and_preserves_gaps(self):
        state = LayerState(query="question", structured_summary="summary", notebook_id="n", hop_count=1,
                           accumulated_queries=["old"])
        response = {"facts": [], "requirements": ["missing evidence"], "is_satisfied": False,
                    "queries": ["old", "new search", "new search"]}
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(response)))])
        with patch("app.services.rag.l3.client.chat.completions.create", new_callable=AsyncMock, return_value=completion) as call:
            updates = await planner(state)
        state = state.model_copy(update=updates)
        self.assertEqual(state.current_queries, ["new search"])
        self.assertEqual(state.requirements, ["missing evidence"])
        self.assertEqual(planner_conditionality(state), "retrieve")
        self.assertEqual(call.call_args.kwargs["extra_body"]["reasoning"], {"enabled": False})
        state.is_satisfied = True
        self.assertEqual(planner_conditionality(state), END)
        state.is_satisfied = False
        state.current_queries = []
        self.assertEqual(planner_conditionality(state), END)
        state.current_queries = ["new search"]
        state.max_hops = 2
        state.hop_count = 2
        self.assertEqual(planner_conditionality(state), END)

    def test_graph_compiles(self):
        self.assertIsNotNone(build_graph(None))


if __name__ == "__main__":
    unittest.main()
