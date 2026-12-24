import asyncio
from json import JSONDecodeError

from fastapi import APIRouter, HTTPException, Query
from httpx import HTTPError
from openai import APIError
from pydantic import ValidationError
from weaviate.exceptions import WeaviateBaseError

from app.core.exceptions import HereshkoError
from app.schemas.testweaver import (
    ObjectiveQuestion,
    ObjectiveQuestionList,
    Result,
    SubjectiveQuestion,
    SubjectiveQuestionList,
)
from app.services.testweaver.generator import (
    InsufficientEvidence,
    MissingSummaries,
    generate_test,
    subjective_compare_answers,
)
from app.storage.database import list_sources


router = APIRouter()


async def _generate_test(document_id: str, notebook_id: str, number_of_questions: int, mode):
    sources = await asyncio.to_thread(list_sources, notebook_id)
    if not any(source["document_id"] == document_id for source in sources):
        raise HTTPException(404, "Source not found in the notebook.")

    try:
        return await generate_test(document_id, notebook_id, number_of_questions, mode)
    except (MissingSummaries, InsufficientEvidence) as error:
        raise HTTPException(409, str(error)) from error
    except (JSONDecodeError, ValidationError) as error:
        raise HTTPException(502, "Test generation returned invalid data. Try generating again.") from error
    except (APIError, HTTPError, WeaviateBaseError, HereshkoError) as error:
        raise HTTPException(502, "Could not generate the test. Try generating again.") from error


@router.post("/testweaver/subjective/generate", response_model=SubjectiveQuestionList)
async def subjective_generation(
    document_id: str,
    notebook_id: str,
    number_of_questions: int = Query(ge=1, le=3),
):
    return await _generate_test(document_id, notebook_id, number_of_questions, "subjective")


@router.post("/testweaver/objective/generate", response_model=ObjectiveQuestionList, response_model_exclude_none=True)
async def objective_generation(
    document_id: str,
    notebook_id: str,
    number_of_questions: int = Query(ge=1, le=10),
):
    return await _generate_test(document_id, notebook_id, number_of_questions, "objective")


@router.post("/testweaver/subjective/submit")
async def compare_subjective(question_list: list[SubjectiveQuestion], answer_list: list[str]) -> list[Result]:
    if len(question_list) != len(answer_list):
        raise HTTPException(422, "Each question must have an answer.")
    return [
        await subjective_compare_answers(question.question, question.expected_answer, answer)
        for question, answer in zip(question_list, answer_list)
    ]


@router.post("/testweaver/objective/submit")
async def compare_objective(question_list: list[ObjectiveQuestion], provided_answers_list: list[str]) -> list[Result]:
    if len(question_list) != len(provided_answers_list):
        raise HTTPException(422, "Each question must have an answer.")
    results = []
    for question, answer in zip(question_list, provided_answers_list):
        correct_option = next(option.content for option in question.options if option.is_correct)
        if answer == correct_option:
            results.append(Result(correctness="correct", score=10))
        else:
            explanation = (question.explanation or "").strip()
            results.append(Result(
                correctness="incorrect",
                score=0,
                points_to_improve=[explanation] if explanation else None,
            ))
    return results
