import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_testweaver
from app.core.summarization import SectionSummary
from app.services.rag import l1, reranker
from app.services.rag.weaviate_service import WeaviateService
from app.services.testweaver import generator


TOPICS = ["Evaporation", "Precipitation"]
SUMMARIES = [
    SectionSummary(section_name="Evaporation", type="mode_b", description="Water becomes vapor."),
    SectionSummary(section_name="Precipitation", type="mode_b", description="Water returns to Earth."),
]
SUBJECTIVE = {"question": "Explain evaporation.", "expected_answer": "Liquid water becomes vapor.", "difficulty": "easy"}
OBJECTIVE = {
    "question": "What does water become during evaporation?",
    "difficulty": "easy",
    "explanation": "Evaporation changes liquid water into water vapor.",
    "options": [
        {"content": content, "is_correct": content == "Vapor"}
        for content in ("Ice", "Vapor", "Salt", "Rain")
    ],
}


def completion(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class TestWeaverRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(routes_testweaver.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.sources = self.enterContext(patch.object(routes_testweaver, "list_sources", return_value=[{"document_id": "doc"}]))
        self.summaries = self.enterContext(patch.object(generator, "load_summaries", return_value=SUMMARIES))
        self.embed = self.enterContext(patch.object(l1, "embed_query", new_callable=AsyncMock, return_value=[0.1]))
        service = WeaviateService.__new__(WeaviateService)
        self.search = Mock(side_effect=lambda query, **_: [
            SimpleNamespace(child_id=f"{query}-1", parent_id="shared", content="First child match."),
            SimpleNamespace(child_id=f"{query}-2", parent_id="shared", content="Second child match."),
            SimpleNamespace(child_id=query, parent_id=query, content="Another child match."),
        ])
        self.fetch_parents = Mock(side_effect=lambda ids: [
            SimpleNamespace(parent_id=parent_id, content=f"Parent passage about {parent_id}.")
            for parent_id in ids
        ])
        service.retrieve_chunks = self.search
        service.get_parents_by_ids = self.fetch_parents
        service.get_ordered_children = Mock(side_effect=AssertionError("Testweaver should fetch parents."))
        self.enterContext(patch.object(reranker, "rerank_chunks", new=AsyncMock(side_effect=lambda query, chunks: chunks)))
        self.enterContext(patch.object(generator, "get_weaviate_service", return_value=service))
        self.create = self.enterContext(patch.object(
            generator.async_openrouter_client.chat.completions, "create", new_callable=AsyncMock,
        ))
        self.create.side_effect = self.model
        self.topics = TOPICS
        self.questions = [SUBJECTIVE]

    async def model(self, **arguments):
        schema = arguments.get("response_format", {}).get("json_schema", {}).get("name")
        if schema == "TopicSet":
            return completion(json.dumps({"topics": self.topics}))
        if schema in ("ObjectiveQuestionList", "SubjectiveQuestionList"):
            return completion(json.dumps({"questions": self.questions}))
        self.fail(f"Unexpected model call with response schema {schema!r}")

    def generate(self, mode="subjective", count=1):
        return self.client.post(f"/testweaver/{mode}/generate", params={
            "notebook_id": "nb", "document_id": "doc", "number_of_questions": count,
        })

    def test_plans_then_collects_notebook_evidence_then_generates_both_modes(self):
        for mode, count, template in (("subjective", 3, SUBJECTIVE), ("objective", 10, OBJECTIVE)):
            with self.subTest(mode=mode):
                self.create.reset_mock()
                self.embed.reset_mock()
                self.search.reset_mock()
                self.fetch_parents.reset_mock()
                self.questions = [{**template, "question": f"{template['question']} {index}"} for index in range(count)]
                response = self.generate(mode, count)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {"questions": self.questions})
                plan, final = [entry.kwargs for entry in self.create.await_args_list]
                self.assertEqual(json.loads(plan["messages"][1]["content"]), [summary.model_dump() for summary in SUMMARIES])
                self.assertEqual(plan["response_format"]["json_schema"]["name"], "TopicSet")
                self.embed.assert_has_awaits([call(topic) for topic in TOPICS], any_order=True)
                self.assertCountEqual(self.search.call_args_list, [
                    call(query=topic, notebook_id="nb", embeddings=[0.1], limit=30,
                         seen_parent_ids=None, source_ids=None)
                    for topic in TOPICS
                ])
                self.fetch_parents.assert_called_once_with(["shared", *TOPICS])
                self.assertIn(f"exactly {count}", final["messages"][0]["content"])
                self.assertIn("The learner sees only the question", final["messages"][0]["content"])
                self.assertIn("label the actual and predicted classes", final["messages"][0]["content"])
                self.assertIn(r"\( ... \) for inline math and \[ ... \] for display math", final["messages"][0]["content"])
                self.assertEqual(final["response_format"]["json_schema"]["name"], f"{mode.title()}QuestionList")
                self.assertEqual(json.loads(final["messages"][1]["content"]), [
                    "Parent passage about shared.",
                    "Parent passage about Evaporation.",
                    "Parent passage about Precipitation.",
                ])

    def test_missing_summaries_block_model_calls(self):
        self.summaries.side_effect = FileNotFoundError
        response = self.generate()
        self.assertEqual(response.status_code, 409)
        self.assertIn("Generate summaries", response.json()["detail"])
        self.create.assert_not_called()

    def test_foreign_source_and_invalid_count_block_model_calls(self):
        self.sources.return_value = []
        self.assertEqual(self.generate().status_code, 404)
        self.assertEqual(self.generate(count=4).status_code, 422)
        self.summaries.assert_not_called()
        self.create.assert_not_called()

    def test_invalid_topics_block_retrieval(self):
        self.topics = [" "]
        self.assertEqual(self.generate().status_code, 502)
        self.search.assert_not_called()

    def test_retrieves_only_the_first_five_topics_from_an_oversized_plan(self):
        self.topics = [f"Topic {number}" for number in range(1, 8)]

        response = self.generate()

        self.assertEqual(response.status_code, 200, response.text)
        self.embed.assert_has_awaits([call(topic) for topic in self.topics[:5]], any_order=True)
        self.assertEqual(self.embed.await_count, 5)
        self.fetch_parents.assert_called_once_with(["shared", *self.topics[:5]])

    def test_insufficient_evidence_skips_final_model_call(self):
        self.search.side_effect = [[], [SimpleNamespace(parent_id="blank")]]
        self.fetch_parents.side_effect = None
        self.fetch_parents.return_value = [SimpleNamespace(parent_id="blank", content=" ")]
        response = self.generate()
        self.assertEqual(response.status_code, 409)
        self.assertIn("Try fewer questions", response.json()["detail"])
        self.assertEqual(self.create.await_count, 1)

    def test_wrong_question_count_and_invalid_flags_are_rejected(self):
        self.assertEqual(self.generate(count=2).status_code, 409)
        self.questions = [SUBJECTIVE, SUBJECTIVE]
        self.assertEqual(self.generate().status_code, 502)
        for flag in (True, "false"):
            with self.subTest(flag=flag):
                options = [{"content": "Ice", "is_correct": flag}, *OBJECTIVE["options"][1:]]
                self.questions = [{**OBJECTIVE, "options": options}]
                self.assertEqual(self.generate("objective").status_code, 502)

    def test_both_modes_grade_the_new_question_types(self):
        legacy_question = {key: value for key, value in OBJECTIVE.items() if key != "explanation"}
        result = self.client.post("/testweaver/objective/submit", json={
            "question_list": [OBJECTIVE, OBJECTIVE, legacy_question],
            "provided_answers_list": ["Vapor", "Ice", "Rain"],
        })
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual([grade["score"] for grade in result.json()], [10, 0, 0])
        self.assertEqual([grade["points_to_improve"] for grade in result.json()], [
            None, [OBJECTIVE["explanation"]], None,
        ])
        self.create.assert_not_awaited()

        self.create.side_effect = None
        self.create.return_value = completion('{"correctness": "correct", "score": 10}')
        result = self.client.post("/testweaver/subjective/submit", json={
            "question_list": [SUBJECTIVE], "answer_list": ["Water turns into vapor."],
        })
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()[0]["score"], 10)
        self.assertIn(SUBJECTIVE["expected_answer"], self.create.call_args.kwargs["messages"][0]["content"])
