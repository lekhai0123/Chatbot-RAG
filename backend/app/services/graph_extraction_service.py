import traceback
from datetime import datetime, timezone

from app.services.llm_service import llm_service
from app.services.neo4j_service import neo4j_service
from app import database


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _upsert_job(doc_id: str, file_name: str, **fields):
    """Insert or update a graph_jobs row."""
    with database.get_conn() as conn:
        existing = conn.execute(
            "SELECT doc_id FROM graph_jobs WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        if existing:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(
                f"UPDATE graph_jobs SET {sets} WHERE doc_id = ?",
                (*fields.values(), doc_id)
            )
        else:
            cols = "doc_id, file_name, " + ", ".join(fields.keys())
            placeholders = ", ".join("?" * (2 + len(fields)))
            conn.execute(
                f"INSERT INTO graph_jobs ({cols}) VALUES ({placeholders})",
                (doc_id, file_name, *fields.values())
            )


def _increment(doc_id: str, entities: int, relations: int):
    with database.get_conn() as conn:
        conn.execute(
            """UPDATE graph_jobs
               SET processed_chunks     = processed_chunks + 1,
                   entities_extracted   = entities_extracted + ?,
                   relations_extracted  = relations_extracted + ?
               WHERE doc_id = ?""",
            (entities, relations, doc_id)
        )


class GraphExtractionService:
    def get_status(self, doc_id: str) -> dict | None:
        with database.get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM graph_jobs WHERE doc_id = ?", (doc_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_all_status(self) -> list[dict]:
        """Only jobs for documents that aren't in the trash — a soft-deleted
        document's graph job shouldn't keep showing as active/done here."""
        with database.get_conn() as conn:
            rows = conn.execute(
                """
                SELECT j.* FROM graph_jobs j
                JOIN documents d ON d.doc_id = j.doc_id
                WHERE d.deleted_at IS NULL
                ORDER BY j.started_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def run_extraction(self, doc_id: str, file_name: str, chunks: list[dict]):
        _upsert_job(doc_id, file_name,
                    status="running",
                    total_chunks=len(chunks),
                    processed_chunks=0,
                    entities_extracted=0,
                    relations_extracted=0,
                    started_at=_now(),
                    finished_at=None,
                    error=None)

        if not neo4j_service.is_connected():
            _upsert_job(doc_id, file_name,
                        status="skipped",
                        error="Neo4j not connected",
                        finished_at=_now())
            print(f"[GRAPH] neo4j not connected, skipping {doc_id[:8]}", flush=True)
            return

        try:
            neo4j_service.upsert_document(doc_id, file_name)

            all_entities_by_type: dict[str, list[str]] = {}
            all_relations: list[dict] = []

            for chunk in chunks:
                chunk_id: str = chunk["chunk_id"]
                chunk_text: str = chunk["text"]

                neo4j_service.upsert_chunk(chunk_id=chunk_id, doc_id=doc_id,
                                           file_name=file_name)

                extracted = llm_service.extract_entities(chunk_text, chunk_id=chunk_id)
                entities = extracted.get("entities", [])
                relations = extracted.get("relations", [])

                for ent in entities:
                    name = str(ent.get("name", "")).strip()
                    etype = str(ent.get("type", "")).strip()
                    if not name or not etype:
                        continue
                    neo4j_service.upsert_entity(name, etype)
                    neo4j_service.link_entity_to_chunk(name, chunk_id)
                    bucket = all_entities_by_type.setdefault(etype, [])
                    if name not in bucket:
                        bucket.append(name)

                for rel in relations:
                    all_relations.append({**rel, "_chunk_id": chunk_id})
                _increment(doc_id, len(entities), len(relations))
                print(
                    f"[GRAPH] {doc_id[:8]} chunk {len(all_entities_by_type)} types"
                    f" → {len(entities)}e {len(relations)}r",
                    flush=True
                )

            for rel in all_relations:
                subject = str(rel.get("subject", "")).strip()
                obj = str(rel.get("object", "")).strip()
                rel_type = str(rel.get("relation", "")).strip()
                evidence = str(rel.get("evidence", ""))
                rel_chunk_id = rel.get("_chunk_id", "")
                try:
                    confidence = float(rel.get("confidence", 0.0))
                except (TypeError, ValueError):
                    confidence = 0.0
                if subject and obj and rel_type:
                    neo4j_service.upsert_relation(subject, obj, rel_type, evidence, confidence)
                    # Ensure entities mentioned in relations are linked to their chunk
                    if rel_chunk_id:
                        neo4j_service.link_entity_to_chunk(subject, rel_chunk_id)
                        neo4j_service.link_entity_to_chunk(obj, rel_chunk_id)

            total_entities = sum(len(v) for v in all_entities_by_type.values())
            print(f"[GRAPH] {doc_id[:8]} normalizing {total_entities} entities...", flush=True)
            alias_groups = llm_service.normalize_entities(all_entities_by_type)
            if alias_groups:
                neo4j_service.merge_alias_groups(alias_groups)
                print(f"[GRAPH] {doc_id[:8]} merged {len(alias_groups)} alias groups", flush=True)

            # Update counts with actual unique nodes/edges stored in Neo4j
            actual_entities, actual_relations = neo4j_service.count_doc_graph(doc_id)
            _upsert_job(doc_id, file_name,
                        status="done",
                        entities_extracted=actual_entities,
                        relations_extracted=actual_relations,
                        finished_at=_now())
            print(f"[GRAPH] {doc_id[:8]} extraction complete "
                  f"({actual_entities} entities, {actual_relations} relations in Neo4j)", flush=True)

        except Exception as e:
            _upsert_job(doc_id, file_name,
                        status="failed",
                        error=str(e),
                        finished_at=_now())
            print(f"[GRAPH] {doc_id[:8]} extraction failed: {e}", flush=True)
            traceback.print_exc()


graph_extraction_service = GraphExtractionService()
