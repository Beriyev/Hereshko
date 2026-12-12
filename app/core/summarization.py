from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Formula(BaseModel):
    formula_name: str
    chapter_name: str | None = None
    expression: str
    description: str


class SectionSummary(BaseModel):
    section_name: str
    type: Literal["mode_a", "mode_b"]
    description: str
    formulas: list[Formula] = Field(default_factory=list)


class Section(SectionSummary):
    section_id: UUID
    token_range: tuple[int, int]

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        start, end = self.token_range
        if start < 0 or end <= start:
            raise ValueError("token_range must contain a nonnegative start and a greater end offset.")
        return self
