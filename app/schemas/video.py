from typing import Self

from pydantic import BaseModel, Field, field_validator, model_validator


class VideoSegment(BaseModel):
    start_seconds: float = Field(
        ge=0, allow_inf_nan=False, description="Start time in seconds from the beginning of the video."
    )
    end_seconds: float = Field(
        gt=0, allow_inf_nan=False, description="End time in seconds from the beginning of the video."
    )
    explanation: str = Field(
        min_length=1, description="A standalone explanation of what is said and shown in this segment."
    )

    @field_validator("explanation")
    @classmethod
    def strip_explanation(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Explanation must not be blank")
        return value

    @model_validator(mode="after")
    def validate_timestamp_order(self) -> Self:
        if self.end_seconds <= self.start_seconds:
            raise ValueError("End time must be after start time")
        return self


class Video(BaseModel):
    segments: list[VideoSegment] = Field(min_length=1, description="Video segments in chronological order.")
