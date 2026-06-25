from pydantic import BaseModel


class ChatRequest(BaseModel):
    question: str
    top_k: int | None = None


class RetrieveRequest(BaseModel):
    question: str
    top_k: int | None = None