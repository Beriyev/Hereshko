from pydantic import BaseModel, Field

from app.core.chunking import ChildChunk

class Fact(BaseModel):
    fact_id: str = Field(description="Unique identifier for the fact. Keep it unchanged when carrying a fact forward.")
    fact_description: str = Field(description="A supported finding, caveat, or point of disagreement relevant to the question.")
    parent_id: str = Field(description="Exact parent label (P1, P2, etc.) from the chunk that supports this fact.")


class Assessment(BaseModel):
    facts: list[Fact] = Field(description="All supported facts to carry forward, including new findings from this batch.")
    requirements: list[str] = Field(description="Specific pieces of evidence still needed to answer the question. Empty when covered.")
    is_satisfied: bool = Field(default=False, description="True when the evidence covers every material part of the question.")


class AssessmentAndPlan(Assessment):
    queries: list[str] = Field(
        max_length=3,
        description="Self-contained searches for unresolved requirements; empty when satisfied or no useful search remains.",
    )


class LayerState(BaseModel):
    query: str
    structured_summary: str
    notebook_id: str
    session_id: str | None = None
    source_ids: list[str] | None = None
    requirements: list[str] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    seen_parents: set[str] = Field(default_factory=set)
    parent_map: dict[str, str] = Field(default_factory=dict)
    parent_counter: int = 0
    current_queries: list[str] = Field(default_factory=list)
    current_chunks: list[ChildChunk] = Field(default_factory=list)
    current_parent_ids: list[str] = Field(default_factory=list)
    accumulated_queries: list[str] = Field(default_factory=list)
    accumulated_evidence: set[str] = Field(default_factory=set)
    is_satisfied: bool = False
    hop_count: int = 0
    max_hops: int = Field(default=5, ge=1, le=10)
    empty_wave_retry_used: bool = False
