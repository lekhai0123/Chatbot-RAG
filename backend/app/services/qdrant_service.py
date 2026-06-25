import time
from uuid import uuid4
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance, PointStruct, Filter, FieldCondition, MatchValue, MatchAny, FilterSelector
from app.config import settings


class QdrantService:
    def __init__(self):
        self.client = QdrantClient(url=settings.qdrant_url)
        self.collection_name = settings.qdrant_collection
        self._ensure_collection_with_retry()

    def _ensure_collection_with_retry(self, max_attempts: int = 15, delay: float = 2.0):
        for attempt in range(max_attempts):
            try:
                self.ensure_collection()
                if attempt > 0:
                    print(f"[QDRANT] connected after {attempt + 1} attempts", flush=True)
                return
            except Exception as e:
                if attempt < max_attempts - 1:
                    print(
                        f"[QDRANT] not ready (attempt {attempt + 1}/{max_attempts}), "
                        f"retrying in {delay:.0f}s… ({e})",
                        flush=True
                    )
                    time.sleep(delay)
                else:
                    raise

    def ensure_collection(self):
        collections = self.client.get_collections().collections
        names = [collection.name for collection in collections]

        if self.collection_name not in names:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=settings.embedding_dim,
                    distance=Distance.COSINE
                )
            )

    def upsert_chunks(self, doc_id: str, file_name: str, chunks: list[str],
                      vectors: list[list[float]], batch_size: int = 100):
        points = [
            PointStruct(
                id=str(uuid4()),
                vector=vectors[i],
                payload={
                    "doc_id": doc_id,
                    "file_name": file_name,
                    "chunk_id": i,
                    "text": chunk,
                }
            )
            for i, chunk in enumerate(chunks)
        ]

        for start in range(0, len(points), batch_size):
            self.client.upsert(
                collection_name=self.collection_name,
                points=points[start:start + batch_size],
            )

        return len(points)

    def mark_deleted(self, doc_id: str, deleted: bool = True):
        """Soft-delete or restore all points for a doc_id."""
        self.client.set_payload(
            collection_name=self.collection_name,
            payload={"deleted": deleted},
            points=Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])
        )

    def search(self, query_vector: list[float], top_k: int):
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=Filter(
                must_not=[FieldCondition(key="deleted", match=MatchValue(value=True))]
            ),
            limit=top_k,
            with_payload=True
        )

        results = response.points

        return [
            {
                "score": result.score,
                "doc_id": result.payload.get("doc_id"),
                "file_name": result.payload.get("file_name"),
                "chunk_id": result.payload.get("chunk_id"),
                "text": result.payload.get("text")
            }
            for result in results
        ]

    def list_documents(self):
        documents = {}
        offset = None

        while True:
            points, next_offset = self.client.scroll(
                collection_name=self.collection_name,
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False
            )

            for point in points:
                payload = point.payload or {}
                doc_id = payload.get("doc_id")
                file_name = payload.get("file_name")

                if not doc_id:
                    continue

                if doc_id not in documents:
                    documents[doc_id] = {
                        "doc_id": doc_id,
                        "file_name": file_name or "unknown",
                        "chunk_count": 0
                    }

                documents[doc_id]["chunk_count"] += 1

            if next_offset is None:
                break

            offset = next_offset

        return list(documents.values())

    def get_chunks_by_doc_id(self, doc_id: str) -> list[dict]:
        """Return all chunks for a doc_id. chunk_id is formatted as '{doc_id}_{index}'."""
        raw: list[dict] = []
        offset = None
        while True:
            points, next_offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(
                            key="doc_id",
                            match=MatchValue(value=doc_id)
                        )
                    ]
                ),
                limit=100,
                offset=offset,
                with_payload=True,
                with_vectors=False
            )
            for point in points:
                payload = point.payload or {}
                idx = payload.get("chunk_id", 0)
                raw.append({
                    "_idx": idx,
                    "chunk_id": f"{doc_id}_{idx}",
                    "text": payload.get("text", ""),
                    "file_name": payload.get("file_name", "")
                })
            if next_offset is None:
                break
            offset = next_offset
        raw.sort(key=lambda c: c["_idx"])
        return [{"chunk_id": c["chunk_id"], "text": c["text"], "file_name": c["file_name"]} for c in raw]

    def _scroll_points(self, filt, limit: int):
        points, _ = self.client.scroll(
            collection_name=self.collection_name,
            scroll_filter=filt,
            limit=limit,
            with_payload=True,
            with_vectors=True,
        )
        return points

    def get_vectors_sample(
        self,
        doc_id: str | None = None,
        max_points: int = 150,
        doc_ids: list[str] | None = None,
    ) -> tuple[list[dict], list[list[float]]]:
        """Return metadata + vectors for up to max_points points (for similarity viz).

        If doc_id is set, samples only within that document. If doc_ids (multiple)
        is given instead, the max_points budget is split evenly across documents so
        that every document gets represented in the "show all" view instead of the
        first-scrolled document crowding out the rest.
        """
        if doc_id:
            points = self._scroll_points(
                Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]),
                max_points,
            )
        elif doc_ids:
            per_doc_limit = max(1, max_points // len(doc_ids))
            points = []
            for did in doc_ids:
                points.extend(self._scroll_points(
                    Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=did))]),
                    per_doc_limit,
                ))
        else:
            points = self._scroll_points(None, max_points)

        metas: list[dict] = []
        vecs: list[list[float]] = []
        for point in points:
            if not isinstance(point.vector, list):
                continue
            metas.append({
                "id": str(point.id),
                "doc_id": point.payload.get("doc_id"),
                "file_name": point.payload.get("file_name"),
                "chunk_id": point.payload.get("chunk_id"),
                "text": (point.payload.get("text") or "")[:300],
            })
            vecs.append(point.vector)
        return metas, vecs

    def get_texts_for_chunk_ids(self, chunk_ids: list[str]) -> dict[str, str]:
        """Fetch {chunk_id: text} for a specific set of chunk_id strings.

        chunk_id format: "{doc_id}_{integer_index}"
        Groups by doc_id and uses MatchAny to fetch only the requested chunks.
        """
        if not chunk_ids:
            return {}

        by_doc: dict[str, list[int]] = {}
        for cid in chunk_ids:
            doc_id, _, idx_str = cid.rpartition("_")
            try:
                by_doc.setdefault(doc_id, []).append(int(idx_str))
            except ValueError:
                pass

        result: dict[str, str] = {}
        for doc_id, indices in by_doc.items():
            points, _ = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(key="doc_id", match=MatchValue(value=doc_id)),
                        FieldCondition(key="chunk_id", match=MatchAny(any=indices)),
                    ]
                ),
                limit=len(indices) + 5,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                idx = payload.get("chunk_id")
                if idx is not None:
                    result[f"{doc_id}_{idx}"] = payload.get("text", "")
        return result

    def reset_collection(self):
        """Drop and recreate the collection — removes all vectors."""
        self.client.delete_collection(self.collection_name)
        self.ensure_collection()

    def delete_by_doc_id(self, doc_id: str):
        selector = FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(
                        key="doc_id",
                        match=MatchValue(value=doc_id)
                    )
                ]
            )
        )

        self.client.delete(
            collection_name=self.collection_name,
            points_selector=selector
        )


qdrant_service = QdrantService()