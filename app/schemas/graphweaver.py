from pydantic import BaseModel

class MindMapNode(BaseModel):
    id: str
    parent_id: str | None
    title: str
    summary: str

class MindMap(BaseModel):
    nodes: list[MindMapNode]

class SavedMindMap(MindMap):
    name: str
    query: str | None

class SaveMindMapRequest(MindMap):
    title: str
    query: str | None = None

class MindMapRequest(BaseModel):
    document_id: str
    query: str | None = None
