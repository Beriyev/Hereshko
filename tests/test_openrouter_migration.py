import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi import FastAPI
from openai import OpenAI

from app.api import routes_chat, routes_graphweaver
from app.clients.openrouter_client import openrouter_extra_body, structured_options
from app.schemas.graphweaver import MindMap
from app.schemas.chat import ChatRequest, QueryList
from app.schemas.testweaver import MCQQuestion, Question, Result, Topic, TopicSet
from app.core.exceptions import HereshkoError
from app.services.graphweaver import generator as graph
from app.services.rag import l0, l1, l2, llm
from app.services.testweaver import generator as study


def completion(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class OpenRouterTests(unittest.TestCase):
    def test_sdk_sends_schema_and_routing_parameters(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={"choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}]})

        with OpenAI(api_key="test", base_url="https://openrouter.ai/api/v1", http_client=httpx.Client(transport=httpx.MockTransport(respond))) as client:
            client.chat.completions.create(model="deepseek/test:nitro", messages=[{"role": "user", "content": "test"}], **structured_options(MindMap, model="deepseek/test:nitro"))
        self.assertEqual(str(requests[0].url), "https://openrouter.ai/api/v1/chat/completions")
        body = json.loads(requests[0].content)
        self.assertEqual(body["response_format"]["json_schema"]["schema"], MindMap.model_json_schema())
        self.assertTrue(body["provider"]["require_parameters"])
        self.assertEqual(body["provider"]["quantizations"], ["fp4", "mxfp4", "nvfp4", "fp8", "mxfp8"])
        self.assertEqual(body["reasoning"], {"enabled": False})

    def test_quantization_filter_is_specific_to_deepseek(self):
        self.assertEqual(openrouter_extra_body(model="deepseek/test")["provider"], {"quantizations": ["fp4", "mxfp4", "nvfp4", "fp8", "mxfp8"]})
        self.assertNotIn("provider", openrouter_extra_body(model="test/model"))

    def test_mindmap_sends_section_summaries_and_optional_query(self):
        data = {"nodes": [{"id": "root", "parent_id": None, "title": "Topic", "summary": "Summary"}]}
        sections = [
            SimpleNamespace(section_name="Evaporation", description="Water becomes vapor."),
            SimpleNamespace(section_name="Precipitation", description="Water returns to Earth."),
        ]
        for query in (None, " \t ", "  How does precipitation form?  "):
            with self.subTest(query=query):
                expected_input = {
                    "summary_block": "Section: Evaporation\nWater becomes vapor.\n\n"
                    "Section: Precipitation\nWater returns to Earth.",
                }
                if query and query.strip():
                    expected_input["query"] = query.strip()
                client = Mock()
                client.chat.completions.create.return_value = completion(json.dumps(data))
                with patch.object(graph, "load_summaries", return_value=sections) as load, patch.object(graph, "openrouter_client", client):
                    self.assertEqual(graph.generate_mindmap("doc", query), data)
                load.assert_called_once_with(document_id="doc")
                client.chat.completions.create.assert_called_once()
                args = client.chat.completions.create.call_args.kwargs
                self.assertIn("cover the main ideas across the entire chapter", args["messages"][0]["content"])
                self.assertEqual(json.loads(args["messages"][1]["content"]), expected_input)
                self.assertEqual(args["response_format"]["json_schema"]["name"], "MindMap")

    def test_topics_send_source_and_cache_validated_result(self):
        data = {"topics": [{"id": "t", "title": "Title", "summary": "Summary", "key_points": ["Fact"]}]}
        client = Mock()
        client.chat.completions.create.return_value = completion(json.dumps(data))
        study.topic_cache.clear()
        self.addCleanup(study.topic_cache.clear)
        with patch.object(study, "load_document", return_value=SimpleNamespace(content="source text")), patch.object(study, "openrouter_client", client):
            self.assertEqual(study.generate_topics("doc", model="test/model"), data)
            self.assertEqual(study.generate_topics("doc", model="test/model"), data)
        client.chat.completions.create.assert_called_once()
        args = client.chat.completions.create.call_args.kwargs
        self.assertEqual(args["messages"][1]["content"], "source text")
        self.assertEqual(args["response_format"]["json_schema"]["schema"], TopicSet.model_json_schema())

    def test_empty_response_does_not_get_cached(self):
        client = Mock()
        client.chat.completions.create.return_value = completion(None)
        study.topic_cache.clear()
        with patch.object(study, "load_document", return_value=SimpleNamespace(content="source")), patch.object(study, "openrouter_client", client):
            with self.assertRaisesRegex(HereshkoError, "no topic content"):
                study.generate_topics("doc", model="test/model")
        self.assertNotIn(("doc", "test/model"), study.topic_cache)


class AsyncOpenRouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_l0_answers_the_resolved_query_without_notebook_retrieval(self):
        app = FastAPI()
        app.include_router(routes_chat.router)
        stream = AsyncMock()
        stream.__aiter__.return_value = [SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content="Direct answer"), finish_reason="stop",
        )])]
        with (
            patch.object(l0, "resolve", new_callable=AsyncMock, return_value="Resolved question") as resolve,
            patch.object(llm.client.chat.completions, "create", new_callable=AsyncMock, return_value=stream) as create,
            patch.object(llm, "get_chat_summaries") as get_summaries,
            patch.object(llm, "get_window") as get_window,
            patch.object(llm, "save_exchange") as save,
            patch.object(llm, "check_window", new_callable=AsyncMock),
            patch.object(llm, "check_summaries", new_callable=AsyncMock),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
                response = await api.post("/chat/l0", json={
                    "notebook_id": "nb", "session_id": "session", "mode": "l0", "query": "What about it?",
                })
        self.assertEqual(response.status_code, 200)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual([event["type"] for event in events], ["delta", "done"])
        self.assertEqual(events[-1]["response"]["answer"], "Direct answer")
        self.assertEqual(events[-1]["response"]["sources"], [])
        resolve.assert_awaited_once_with("nb", "session", "What about it?", disable_reasoning=True)
        create.assert_awaited_once()
        self.assertEqual(create.call_args.kwargs["messages"], [
            {"role": "system", "content": l0.DIRECT_ANSWER_PROMPT},
            {"role": "user", "content": "Resolved question"},
        ])
        self.assertEqual(create.call_args.kwargs["extra_body"], {"reasoning": {"enabled": False}})
        get_summaries.assert_not_called()
        get_window.assert_not_called()
        save.assert_called_once_with("nb", "session", "Resolved question", "Direct answer")

    async def test_chat_modes_enable_parallel_turbo_only_on_the_final_answer(self):
        service = Mock(
            retrieve_l1_chunks=AsyncMock(return_value=[]),
            get_ordered_children=Mock(return_value=[]),
        )
        empty_graph = AsyncMock()
        empty_graph.__aiter__.return_value = []
        stream = AsyncMock()
        stream.__aiter__.return_value = [SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content="Answer"), finish_reason="stop",
        )])]
        with (
            patch.object(l1, "embed_query", new_callable=AsyncMock, return_value=[]),
            patch.object(l2, "embed_query", new_callable=AsyncMock, return_value=[]),
            patch.object(l2, "decompose", new_callable=AsyncMock, return_value=QueryList(queries=["topic"])),
            patch.object(routes_chat, "load_notebook_summaries", return_value=""),
            patch.object(routes_chat, "build_graph", return_value=Mock(astream=Mock(return_value=empty_graph))),
            patch.object(llm.client.chat.completions, "create", new_callable=AsyncMock, return_value=stream) as create,
        ):
            for route in (routes_chat.chat_l0, routes_chat.chat_l1, routes_chat.chat_l2, routes_chat.chat_l3):
                with self.subTest(route=route.__name__):
                    create.reset_mock()
                    request = ChatRequest(notebook_id="nb", query="Question", web=True, thinking="low")
                    response = await route(request) if route is routes_chat.chat_l0 else await route(request, service)
                    events = [json.loads(chunk) async for chunk in response.body_iterator]
                    self.assertEqual(events[-1]["response"]["answer"], "Answer")
                    create.assert_awaited_once()
                    self.assertEqual(create.call_args.kwargs["extra_body"], {
                        "reasoning": {"effort": "low"},
                        "plugins": [{"id": "web", "engine": "parallel", "mode": "turbo"}],
                    })
            response = await routes_chat.chat_l3(ChatRequest(notebook_id="nb", query="Question"), service)
            events = [json.loads(chunk) async for chunk in response.body_iterator]
            self.assertEqual(events[-1]["response"]["answer"], "Answer")
            self.assertEqual(create.call_args.kwargs["extra_body"], {"reasoning": {"enabled": False}})

    async def test_mindmap_requires_usable_summaries_before_calling_model(self):
        app = FastAPI()
        app.include_router(routes_graphweaver.router)
        client = Mock()
        summary_results = [FileNotFoundError, [], [SimpleNamespace(description=" \n ")]]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            with (
                patch.object(routes_graphweaver, "get_notebook", return_value={"id": "nb"}),
                patch.object(routes_graphweaver, "list_sources", return_value=[{"document_id": "doc"}]),
                patch.object(graph, "load_summaries", side_effect=summary_results),
                patch.object(graph, "openrouter_client", client),
            ):
                for result in summary_results:
                    with self.subTest(summaries=result):
                        response = await api.post("/notebooks/nb/mindmap", json={"document_id": "doc"})
                        self.assertEqual(response.status_code, 409)
                        self.assertEqual(response.json(), {"detail": "Generate summaries for this source first."})
        client.chat.completions.create.assert_not_called()

    async def test_subjective_question_uses_structured_output_and_retrieval(self):
        question = Question(question_id="q", question="Explain?", difficulty="easy")
        client = Mock()
        client.chat.completions.create = AsyncMock(return_value=completion(question.model_dump_json()))
        topic = Topic(id="t", title="Title", summary="Summary", key_points=["Fact"])
        answer = SimpleNamespace(answer="Answer [1]")
        with patch.object(study, "async_openrouter_client", client), patch.object(study, "get_weaviate_service"), patch.object(study, "answer_l1", new_callable=AsyncMock, return_value=answer):
            result, text = await study.subjective_generate_question_and_answer([topic], "nb", model="test/model")
        self.assertEqual(result, question)
        self.assertEqual(text, "Answer ")
        self.assertEqual(client.chat.completions.create.call_args.kwargs["response_format"]["json_schema"]["name"], "Question")

    async def test_mcq_and_grading_use_their_schemas(self):
        mcq = MCQQuestion(question_id="q", question="Which?", difficulty="easy", options=["A", "B", "C", "D"], correct_option="A", explanation="A is right")
        grade = Result(correctness="correct", score=10)
        client = Mock()
        client.chat.completions.create = AsyncMock(side_effect=[completion(mcq.model_dump_json()), completion(grade.model_dump_json())])
        topic = Topic(id="t", title="Title", summary="Summary", key_points=["Fact"])
        with patch.object(study, "async_openrouter_client", client):
            self.assertEqual(await study.objective_generate_question_and_answer([topic], "nb", model="test/model"), mcq)
            self.assertEqual(await study.subjective_compare_answers("Q", "A", "A", model="test/model"), grade)
        schemas = [call.kwargs["response_format"]["json_schema"]["name"] for call in client.chat.completions.create.await_args_list]
        self.assertEqual(schemas, ["MCQQuestion", "Result"])
