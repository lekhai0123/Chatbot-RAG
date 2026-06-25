from fastapi import APIRouter
from app.schemas.chat_schema import RetrieveRequest


router = APIRouter(prefix="/api/retrieve", tags=["Retrieve"])


@router.post("/debug")
def retrieve_debug(request: RetrieveRequest):
    from app.services.rag_service import rag_service

    return {
        "results": rag_service.retrieve(
            question=request.question,
            top_k=request.top_k
        )
    }