from typing import Optional
import numpy as np
from fastapi import APIRouter, BackgroundTasks, HTTPException

from app import database
from app.services.graph_extraction_service import graph_extraction_service
from app.services.qdrant_service import qdrant_service
from app.services.neo4j_service import neo4j_service

router = APIRouter(prefix="/api/graph", tags=["Graph"])


@router.get("/status")
def list_status():
    return graph_extraction_service.list_all_status()


@router.get("/status/{doc_id}")
def get_status(doc_id: str):
    status = graph_extraction_service.get_status(doc_id)
    if status is None:
        raise HTTPException(status_code=404, detail="No extraction job found for this document")
    return status


@router.post("/extract/{doc_id}")
def trigger_extraction(doc_id: str, background_tasks: BackgroundTasks):
    chunks = qdrant_service.get_chunks_by_doc_id(doc_id)
    if not chunks:
        raise HTTPException(status_code=404, detail="Document not found in vector store")
    docs = qdrant_service.list_documents()
    file_name = next((d["file_name"] for d in docs if d["doc_id"] == doc_id), doc_id)
    background_tasks.add_task(
        graph_extraction_service.run_extraction, doc_id, file_name, chunks
    )
    return {"message": "Extraction started", "doc_id": doc_id, "chunk_count": len(chunks)}


@router.get("/entities")
def get_entities(doc_id: Optional[str] = None):
    return {"entities": neo4j_service.get_all_entities(doc_id)}


@router.get("/visualize")
def get_graph_viz(mode: str = "connected"):
    return neo4j_service.get_graph_for_viz(mode)


@router.get("/stats")
def get_stats():
    return neo4j_service.get_stats()


@router.get("/vector-similarity")
def get_vector_similarity(
    doc_id: Optional[str] = None,
    max_points: int = 150,
    threshold: float = 0.70,
    top_k_neighbors: int = 5,
):
    """
    Return a similarity graph: nodes = chunks, edges = cosine similarity >= threshold.
    Only the top_k_neighbors most similar neighbors per node are kept to cap edge count.
    """
    doc_ids = None
    if not doc_id:
        with database.get_conn() as conn:
            rows = conn.execute(
                "SELECT doc_id FROM documents WHERE deleted_at IS NULL"
            ).fetchall()
        doc_ids = [r["doc_id"] for r in rows]

    metas, vecs = qdrant_service.get_vectors_sample(doc_id, max_points, doc_ids=doc_ids)
    if not metas:
        return {"nodes": [], "links": []}

    vectors = np.array(vecs, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    sim_matrix = (vectors / norms) @ (vectors / norms).T

    n = len(metas)
    link_set: set[tuple[int, int]] = set()
    links: list[dict] = []

    for i in range(n):
        row = [
            (j, float(sim_matrix[i, j]))
            for j in range(n)
            if j != i and float(sim_matrix[i, j]) >= threshold
        ]
        row.sort(key=lambda x: x[1], reverse=True)
        for j, sim in row[:top_k_neighbors]:
            key = (min(i, j), max(i, j))
            if key not in link_set:
                link_set.add(key)
                links.append({
                    "source": metas[i]["id"],
                    "target": metas[j]["id"],
                    "similarity": round(sim, 4),
                })

    nodes = [
        {
            "id": m["id"],
            "doc_id": m["doc_id"],
            "file_name": m["file_name"],
            "chunk_id": m["chunk_id"],
            "text": m["text"],
        }
        for m in metas
    ]
    return {"nodes": nodes, "links": links}


@router.post("/reconnect")
def reconnect_neo4j():
    neo4j_service._try_connect()
    connected = neo4j_service.is_connected()
    return {"connected": connected}
