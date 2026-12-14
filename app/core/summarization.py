from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Formula(BaseModel):
    formula_name: str
    chapter_name: str | None = None
    expression: str
    description: str


class Procedure(BaseModel):
    procedure_name: str
    steps: list[str]


class SectionSummary(BaseModel):
    section_name: str
    type: Literal["mode_a", "mode_b"]
    description: str
    formulas: list[Formula] = Field(default_factory=list)
    procedures: list[Procedure] = Field(default_factory=list)


class Section(SectionSummary):
    section_id: UUID
    character_range: tuple[int, int] | None = None
    token_range: tuple[int, int] | None = None

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        range_value = self.character_range if self.character_range is not None else self.token_range
        if range_value is None:
            raise ValueError("A character range or a legacy token range is required.")
        start, end = range_value
        if start < 0 or end <= start:
            raise ValueError("The range must contain a nonnegative start and a greater end offset.")
        return self
