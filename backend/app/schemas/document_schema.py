from pydantic import BaseModel


class TextIngestRequest(BaseModel):
    file_name: str
    text: str


class IngestMetrics(BaseModel):
    parser: str | None = None
    parse_time_sec: float | None = None
    embedding_time_sec: float | None = None
    qdrant_time_sec: float | None = None
    total_time_sec: float | None = None


class TextIngestResponse(BaseModel):
    doc_id: str
    file_name: str
    chunk_count: int
    metrics: IngestMetrics | None = None


class DocumentItem(BaseModel):
    doc_id: str
    file_name: str
    content_type: str | None = None
    file_path: str | None = None
    chunk_count: int
    uploaded_at: str | None = None


class DocumentListResponse(BaseModel):
    documents: list[DocumentItem]