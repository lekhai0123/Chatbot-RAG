import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from fastapi import HTTPException
from app.config import settings
from app.services.embedding_service import embedding_service
from app.services.qdrant_service import qdrant_service
from app.services.chunking_service import chunk_text
from app.services.llm_service import llm_service
from app.services.reranker_service import reranker_service


class RAGService:
    def ingest_text(self, file_name: str, text: str):
        total_start = time.perf_counter()
        doc_id = str(uuid4())

        chunks = chunk_text(text)
        chunk_time = time.perf_counter() - total_start

        print(f"[INGEST] chunk_count={len(chunks)}, chunk_time={chunk_time:.2f}s", flush=True)

        if not chunks:
            raise HTTPException(
                status_code=400,
                detail="Nội dung tài liệu rỗng hoặc không đọc được."
            )

        embed_start = time.perf_counter()
        vectors = embedding_service.embed_texts(chunks)
        embedding_time = time.perf_counter() - embed_start

        print(f"[INGEST] embedding_time={embedding_time:.2f}s", flush=True)

        qdrant_start = time.perf_counter()
        chunk_count = qdrant_service.upsert_chunks(
            doc_id=doc_id,
            file_name=file_name,
            chunks=chunks,
            vectors=vectors
        )
        qdrant_time = time.perf_counter() - qdrant_start
        total_time = time.perf_counter() - total_start

        print(f"[INGEST] qdrant_time={qdrant_time:.2f}s", flush=True)
        print(f"[INGEST] total_time={total_time:.2f}s", flush=True)

        return {
            "doc_id": doc_id,
            "file_name": file_name,
            "chunk_count": chunk_count,
            "metrics": {
                "embedding_time_sec": round(embedding_time, 2),
                "qdrant_time_sec": round(qdrant_time, 2),
                "total_time_sec": round(total_time, 2)
            }
        }

    def ingest_pre_chunked(self, file_name: str, chunks: list[str]):
        """Like ingest_text but skips chunking — each item in chunks is already one chunk."""
        import time as _time
        from uuid import uuid4 as _uuid4

        total_start = _time.perf_counter()
        doc_id = str(_uuid4())

        if not chunks:
            raise HTTPException(status_code=400, detail="Nội dung tài liệu rỗng.")

        print(f"[INGEST] pre-chunked, chunk_count={len(chunks)}", flush=True)

        embed_start = _time.perf_counter()
        vectors = embedding_service.embed_texts(chunks)
        embedding_time = _time.perf_counter() - embed_start

        qdrant_start = _time.perf_counter()
        chunk_count = qdrant_service.upsert_chunks(
            doc_id=doc_id,
            file_name=file_name,
            chunks=chunks,
            vectors=vectors
        )
        qdrant_time = _time.perf_counter() - qdrant_start
        total_time = _time.perf_counter() - total_start

        print(f"[INGEST] embedding_time={embedding_time:.2f}s qdrant_time={qdrant_time:.2f}s total={total_time:.2f}s", flush=True)

        return {
            "doc_id": doc_id,
            "file_name": file_name,
            "chunk_count": chunk_count,
            "metrics": {
                "embedding_time_sec": round(embedding_time, 2),
                "qdrant_time_sec": round(qdrant_time, 2),
                "total_time_sec": round(total_time, 2),
            }
        }

    def delete_document(self, doc_id: str):
        qdrant_service.delete_by_doc_id(doc_id)
        from app.services.neo4j_service import neo4j_service
        neo4j_service.delete_by_doc_id(doc_id)
        return {
            "deleted": True,
            "doc_id": doc_id
        }

    def retrieve(self, question: str, top_k: int | None = None):
        if top_k is None:
            top_k = settings.top_k

        t0 = time.perf_counter()

        # Kick off entity extraction in background immediately,
        # so it runs in parallel with embed + vector search.
        entity_future = None
        executor = None
        if settings.graph_enabled:
            from app.services.neo4j_service import neo4j_service
            if neo4j_service.is_connected():
                executor = ThreadPoolExecutor(max_workers=1)
                entity_future = executor.submit(
                    llm_service.extract_entity_names_simple, question
                )

        query_vector = embedding_service.embed_query(question)
        t_embed = time.perf_counter()

        if settings.reranker_enabled:
            fetch_k = top_k * settings.reranker_fetch_multiplier
        elif settings.graph_enabled:
            fetch_k = max(1, top_k - 3)
        else:
            fetch_k = top_k

        candidates = qdrant_service.search(query_vector, fetch_k)
        t_vector = time.perf_counter()

        # Skip graph if top vector score exceeds threshold (already high-confidence)
        if entity_future is not None and settings.graph_vector_threshold > 0:
            top_score = max((c.get("score", 0.0) for c in candidates), default=0.0)
            if top_score >= settings.graph_vector_threshold:
                entity_future.cancel()
                executor.shutdown(wait=False)
                entity_future = None
                executor = None
                print(
                    f"[RAG] skip graph (top_score={top_score:.3f} >= {settings.graph_vector_threshold})",
                    flush=True
                )

        # Collect graph results (entity extraction likely already done by now)
        t_graph = t_vector
        if entity_future is not None:
            try:
                entity_names = entity_future.result()
                t_entity = time.perf_counter()
                if entity_names:
                    graph_chunks = neo4j_service.get_chunks_for_entities(entity_names)
                    if graph_chunks:
                        # Text is not stored in Neo4j — look it up from Qdrant
                        text_map = qdrant_service.get_texts_for_chunk_ids(
                            [gc["chunk_id"] for gc in graph_chunks]
                        )
                        for gc in graph_chunks:
                            gc["text"] = text_map.get(gc["chunk_id"], "")
                    seen_keys = {f"{r['doc_id']}_{r['chunk_id']}" for r in candidates}
                    for gc in graph_chunks:
                        key = gc["chunk_id"]
                        if key not in seen_keys:
                            candidates.append(gc)
                            seen_keys.add(key)
                    print(
                        f"[RAG] graph entities={entity_names} "
                        f"graph_chunks={len(graph_chunks)} merged={len(candidates)}",
                        flush=True
                    )
                t_graph = time.perf_counter()
                waited = max(0.0, t_entity - t_vector)
                print(
                    f"[RAG] entity_extract={t_entity - t0:.2f}s "
                    f"(waited {waited:.2f}s after vector) "
                    f"neo4j={t_graph - t_entity:.2f}s",
                    flush=True
                )
            except Exception as e:
                print(f"[RAG] graph retrieval error: {e}", flush=True)
            finally:
                executor.shutdown(wait=False)

        if settings.reranker_enabled and candidates:
            result = reranker_service.rerank(question, candidates)[:top_k]
        else:
            result = candidates[:top_k]
        t_rerank = time.perf_counter()

        print(
            f"[RAG] retrieve | embed={t_embed-t0:.2f}s "
            f"vector={t_vector-t_embed:.2f}s "
            f"graph={t_graph-t_vector:.2f}s "
            f"rerank={t_rerank-t_graph:.2f}s "
            f"total={t_rerank-t0:.2f}s | chunks={len(result)}",
            flush=True
        )
        return result

    def chat(self, question: str, top_k: int | None = None):
        sources = self.retrieve(question, top_k)

        context = "\n\n".join(
            [
                f"[Nguồn {index + 1} | {source['file_name']} | chunk {source['chunk_id']}]\n{source['text']}"
                for index, source in enumerate(sources)
            ]
        )

        if not context.strip():
            return {
                "answer": "Tôi chưa tìm thấy thông tin này trong tài liệu.",
                "sources": [],
                "metrics": {
                    "llm_time_sec": 0
                }
            }

        answer, llm_time = llm_service.generate(question, context)

        return {
            "answer": answer,
            "sources": sources,
            "metrics": {
                "llm_time_sec": round(llm_time, 2)
            }
        }


rag_service = RAGService()