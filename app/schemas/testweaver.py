from typing import Literal

from pydantic import BaseModel, Field, model_validator


Difficulty = Literal["easy", "medium", "hard"]


class TopicSet(BaseModel):
    topics: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_topics(self):
        topics = [topic.strip().casefold() for topic in self.topics]
        if not all(topics) or len(set(topics)) != len(topics):
            raise ValueError("Topics must be nonblank and distinct.")
        return self


class SubjectiveQuestion(BaseModel):
    question: str = Field(min_length=1)
    expected_answer: str = Field(min_length=1)
    difficulty: Difficulty

    @model_validator(mode="after")
    def validate_text(self):
        if not self.question.strip() or not self.expected_answer.strip():
            raise ValueError("The question and expected answer must be nonblank.")
        return self


class ObjectiveOption(BaseModel):
    content: str = Field(min_length=1)
    is_correct: bool = Field(strict=True)


class ObjectiveQuestion(BaseModel):
    question: str = Field(min_length=1)
    options: list[ObjectiveOption] = Field(min_length=4, max_length=4)
    difficulty: Difficulty
    explanation: str | None = None

    @model_validator(mode="after")
    def validate_options(self):
        options = [option.content.strip().casefold() for option in self.options]
        if not self.question.strip() or not all(options):
            raise ValueError("The question and options must be nonblank.")
        if len(set(options)) != len(options):
            raise ValueError("Objective options must be distinct.")
        if sum(option.is_correct for option in self.options) != 1:
            raise ValueError("Exactly one option must be correct.")
        return self


class SubjectiveQuestionList(BaseModel):
    questions: list[SubjectiveQuestion]


class ObjectiveQuestionList(BaseModel):
    questions: list[ObjectiveQuestion]


class Result(BaseModel):
    correctness: Literal["correct", "partially_correct", "incorrect"]
    score: int = Field(ge=0, le=10)
    points_to_improve: list[str] | None = None
