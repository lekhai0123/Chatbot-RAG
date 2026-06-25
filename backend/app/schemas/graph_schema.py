from typing import Optional
from pydantic import BaseModel


class GraphJobStatus(BaseModel):
    doc_id: str
    file_name: str
    status: str
    total_chunks: int
    processed_chunks: int
    entities_extracted: int
    relations_extracted: int
    started_at: str
    finished_at: Optional[str] = None
    error: Optional[str] = None


class EntityItem(BaseModel):
    name: str
    type: Optional[str] = None
    aliases: list[str] = []


class EntityListResponse(BaseModel):
    entities: list[EntityItem]
