import re
import threading
import time
from app.config import settings


class Neo4jService:
    def __init__(self):
        self.driver = None
        # Run in background so a slow-to-boot Neo4j container never delays
        # FastAPI startup — lets us afford a much longer retry budget too.
        threading.Thread(target=self._connect_with_retry, daemon=True).start()

    def _connect_with_retry(self, max_attempts: int = 15, delay: float = 2.0):
        """Retry on startup since `docker compose up -d` may have just launched
        the Neo4j container — its bolt port can take anywhere from a few seconds
        to over a minute to accept connections even after the container is
        reported as running, especially under load from other startup tasks."""
        for attempt in range(max_attempts):
            self._try_connect()
            if self.driver is not None:
                if attempt > 0:
                    print(f"[NEO4J] connected after {attempt + 1} attempts", flush=True)
                return
            if attempt < max_attempts - 1:
                print(
                    f"[NEO4J] not ready (attempt {attempt + 1}/{max_attempts}), "
                    f"retrying in {delay:.0f}s…",
                    flush=True
                )
                time.sleep(delay)

    def _try_connect(self):
        if self.driver is not None:
            try:
                self.driver.close()
            except Exception:
                pass
            self.driver = None
        try:
            from neo4j import GraphDatabase
            driver = GraphDatabase.driver(
                settings.neo4j_url,
                auth=(settings.neo4j_user, settings.neo4j_password),
                connection_timeout=5
            )
            driver.verify_connectivity()
            self.driver = driver
            self.ensure_indexes()
            print("[NEO4J] connected", flush=True)
        except Exception as e:
            self.driver = None
            print(f"[NEO4J] connection failed: {e}", flush=True)

    def is_connected(self) -> bool:
        if self.driver is None:
            self._try_connect()
        return self.driver is not None

    def ensure_indexes(self):
        with self.driver.session() as session:
            session.run(
                "CREATE INDEX entity_name IF NOT EXISTS FOR (e:Entity) ON (e.name)"
            )
            session.run(
                "CREATE INDEX chunk_id IF NOT EXISTS FOR (c:Chunk) ON (c.chunk_id)"
            )
            session.run(
                "CREATE INDEX chunk_doc_id IF NOT EXISTS FOR (c:Chunk) ON (c.doc_id)"
            )
            try:
                session.run(
                    "CREATE FULLTEXT INDEX entity_fulltext IF NOT EXISTS "
                    "FOR (e:Entity) ON EACH [e.name]"
                )
            except Exception:
                pass  # older Neo4j versions may not support this syntax

    # ── Document ──────────────────────────────────────────────────────────────

    def upsert_document(self, doc_id: str, file_name: str):
        with self.driver.session() as session:
            session.run(
                "MERGE (d:Document {doc_id: $doc_id}) SET d.file_name = $file_name",
                doc_id=doc_id, file_name=file_name
            )

    def mark_deleted(self, doc_id: str, deleted: bool = True):
        """Soft-delete or restore all chunks for a doc_id — mirrors
        qdrant_service.mark_deleted so trashed documents disappear from Graph
        RAG retrieval immediately and reappear on restore, without re-running
        extraction."""
        if not self.is_connected():
            return
        with self.driver.session() as session:
            session.run(
                "MATCH (c:Chunk {doc_id: $doc_id}) SET c.deleted = $deleted",
                doc_id=doc_id, deleted=deleted
            )

    # ── Chunk ─────────────────────────────────────────────────────────────────

    def upsert_chunk(self, chunk_id: str, doc_id: str, file_name: str):
        with self.driver.session() as session:
            session.run(
                """
                MERGE (c:Chunk {chunk_id: $chunk_id})
                SET c.doc_id = $doc_id, c.file_name = $file_name
                WITH c
                MATCH (d:Document {doc_id: $doc_id})
                MERGE (c)-[:PART_OF]->(d)
                """,
                chunk_id=chunk_id, doc_id=doc_id, file_name=file_name
            )

    # ── Entity ────────────────────────────────────────────────────────────────

    def upsert_entity(self, name: str, entity_type: str) -> str:
        """Create or update entity node. Returns canonical name."""
        canonical = self._normalize_name(name)
        with self.driver.session() as session:
            session.run(
                """
                MERGE (e:Entity {name: $canonical})
                ON CREATE SET e.type = $type, e.aliases = []
                ON MATCH SET e.type = $type
                """,
                canonical=canonical, type=entity_type
            )
        return canonical

    def _normalize_name(self, name: str) -> str:
        return name.strip()

    def add_entity_alias(self, canonical: str, alias: str):
        with self.driver.session() as session:
            session.run(
                """
                MATCH (e:Entity {name: $canonical})
                SET e.aliases = CASE
                    WHEN $alias IN e.aliases THEN e.aliases
                    ELSE e.aliases + [$alias]
                END
                """,
                canonical=canonical, alias=alias
            )

    def link_entity_to_chunk(self, entity_name: str, chunk_id: str):
        with self.driver.session() as session:
            session.run(
                """
                MATCH (e:Entity {name: $entity_name})
                MATCH (c:Chunk {chunk_id: $chunk_id})
                MERGE (e)-[:APPEARS_IN]->(c)
                """,
                entity_name=entity_name, chunk_id=chunk_id
            )

    # ── Relation ──────────────────────────────────────────────────────────────

    def upsert_relation(
        self,
        subject: str,
        obj: str,
        relation_type: str,
        evidence: str,
        confidence: float
    ):
        if confidence < settings.graph_confidence_threshold:
            return
        with self.driver.session() as session:
            # MERGE ensures both entity nodes exist even if the LLM used
            # a slightly different name than in the entities list.
            session.run(
                """
                MERGE (s:Entity {name: $subject})
                ON CREATE SET s.type = 'Unknown', s.aliases = []
                MERGE (o:Entity {name: $obj})
                ON CREATE SET o.type = 'Unknown', o.aliases = []
                MERGE (s)-[r:RELATION {type: $type}]->(o)
                SET r.evidence = $evidence, r.confidence = $confidence
                """,
                subject=subject, obj=obj,
                type=relation_type, evidence=evidence, confidence=confidence
            )

    # ── Normalization: merge alias groups ─────────────────────────────────────

    def merge_alias_groups(self, alias_groups: list[dict]):
        """
        alias_groups: [{"canonical": "Đái tháo đường type 2", "aliases": ["T2DM", "Tiểu đường type 2"]}]
        For each alias, redirect all its relationships to the canonical node.
        """
        for group in alias_groups:
            canonical = self._normalize_name(group.get("canonical", ""))
            aliases = [self._normalize_name(a) for a in group.get("aliases", [])]
            if not canonical:
                continue
            for alias in aliases:
                if alias == canonical:
                    continue
                self._merge_entity_into(alias, canonical)

    def _merge_entity_into(self, alias: str, canonical: str):
        """Redirect all edges from alias → canonical, then delete alias node."""
        with self.driver.session() as session:
            # Copy APPEARS_IN edges
            session.run(
                """
                MATCH (alias:Entity {name: $alias})-[:APPEARS_IN]->(c:Chunk)
                MATCH (canon:Entity {name: $canonical})
                MERGE (canon)-[:APPEARS_IN]->(c)
                """,
                alias=alias, canonical=canonical
            )
            # Copy outgoing RELATION edges
            session.run(
                """
                MATCH (alias:Entity {name: $alias})-[r:RELATION]->(target:Entity)
                MATCH (canon:Entity {name: $canonical})
                MERGE (canon)-[:RELATION {type: r.type}]->(target)
                  ON CREATE SET r.evidence = r.evidence, r.confidence = r.confidence
                """,
                alias=alias, canonical=canonical
            )
            # Copy incoming RELATION edges
            session.run(
                """
                MATCH (source:Entity)-[r:RELATION]->(alias:Entity {name: $alias})
                MATCH (canon:Entity {name: $canonical})
                MERGE (source)-[:RELATION {type: r.type}]->(canon)
                  ON CREATE SET r.evidence = r.evidence, r.confidence = r.confidence
                """,
                alias=alias, canonical=canonical
            )
            # Add alias to canonical's aliases list
            session.run(
                """
                MATCH (canon:Entity {name: $canonical})
                SET canon.aliases = CASE
                    WHEN $alias IN canon.aliases THEN canon.aliases
                    ELSE canon.aliases + [$alias]
                END
                """,
                canonical=canonical, alias=alias
            )
            # Delete alias node
            session.run(
                "MATCH (alias:Entity {name: $alias}) DETACH DELETE alias",
                alias=alias
            )

    # ── Retrieval ─────────────────────────────────────────────────────────────

    def get_chunks_for_entities(
        self,
        entity_names: list[str],
        depth: int = 1
    ) -> list[dict]:
        """
        Given a list of entity names, find matching entities in the graph
        (exact + alias match), traverse APPEARS_IN and depth-1 RELATION neighbours,
        return associated chunks as list[{chunk_id, doc_id, file_name, text, score}].
        """
        if not entity_names or not self.is_connected():
            return []

        results = []
        seen_chunk_ids: set[str] = set()

        with self.driver.session() as session:
            for name in entity_names:
                name = name.strip()
                if not name:
                    continue

                # Direct entity match: fulltext index (fast), fallback to CONTAINS scan
                try:
                    records = session.run(
                        """
                        CALL db.index.fulltext.queryNodes("entity_fulltext", $name)
                        YIELD node AS e
                        MATCH (e)-[:APPEARS_IN]->(c:Chunk)
                        WHERE c.deleted IS NULL OR c.deleted = false
                        RETURN c.chunk_id AS chunk_id, c.doc_id AS doc_id,
                               c.file_name AS file_name
                        LIMIT 10
                        """,
                        name=name
                    )
                    records = list(records)
                    if not records:
                        raise Exception("fulltext returned empty, fallback")
                except Exception:
                    records = session.run(
                        """
                        MATCH (e:Entity)
                        WHERE toLower(e.name) CONTAINS toLower($name)
                           OR any(a IN e.aliases WHERE toLower(a) CONTAINS toLower($name))
                        WITH e
                        MATCH (e)-[:APPEARS_IN]->(c:Chunk)
                        WHERE c.deleted IS NULL OR c.deleted = false
                        RETURN c.chunk_id AS chunk_id, c.doc_id AS doc_id,
                               c.file_name AS file_name
                        LIMIT 10
                        """,
                        name=name
                    )
                for rec in records:
                    cid = rec["chunk_id"]
                    if cid not in seen_chunk_ids:
                        seen_chunk_ids.add(cid)
                        results.append({
                            "chunk_id": cid,
                            "doc_id": rec["doc_id"],
                            "file_name": rec["file_name"],
                            "score": 0.0,   # reranker will score this
                            "source": "graph"
                        })

                if depth >= 1:
                    # 1-hop neighbours via RELATION
                    records2 = session.run(
                        """
                        MATCH (e:Entity)
                        WHERE toLower(e.name) CONTAINS toLower($name)
                           OR any(a IN e.aliases WHERE toLower(a) CONTAINS toLower($name))
                        WITH e
                        MATCH (e)-[:RELATION]-(neighbour:Entity)-[:APPEARS_IN]->(c:Chunk)
                        WHERE c.deleted IS NULL OR c.deleted = false
                        RETURN c.chunk_id AS chunk_id, c.doc_id AS doc_id,
                               c.file_name AS file_name
                        LIMIT 10
                        """,
                        name=name
                    )
                    for rec in records2:
                        cid = rec["chunk_id"]
                        if cid not in seen_chunk_ids:
                            seen_chunk_ids.add(cid)
                            results.append({
                                "chunk_id": cid,
                                "doc_id": rec["doc_id"],
                                "file_name": rec["file_name"],
                                "score": 0.0,
                                "source": "graph"
                            })

        return results

    # ── Delete ────────────────────────────────────────────────────────────────

    def delete_by_doc_id(self, doc_id: str):
        """Delete all graph data for a document.
        - Entities exclusive to this doc are fully deleted (with their RELATION edges).
        - Entities shared across docs keep their nodes but lose APPEARS_IN links to this doc.
        - Chunk and Document nodes are always deleted.
        """
        if not self.is_connected():
            return
        with self.driver.session() as session:
            # Delete entities that ONLY appear in this doc's chunks
            session.run(
                """
                MATCH (e:Entity)-[:APPEARS_IN]->(c:Chunk {doc_id: $doc_id})
                WHERE NOT EXISTS {
                    MATCH (e)-[:APPEARS_IN]->(other:Chunk)
                    WHERE other.doc_id <> $doc_id
                }
                DETACH DELETE e
                """,
                doc_id=doc_id
            )
            # Delete chunks and document
            session.run(
                "MATCH (c:Chunk {doc_id: $doc_id}) DETACH DELETE c",
                doc_id=doc_id
            )
            session.run(
                "MATCH (d:Document {doc_id: $doc_id}) DETACH DELETE d",
                doc_id=doc_id
            )

    # ── Visualization ─────────────────────────────────────────────────────────

    def get_graph_for_viz(self, mode: str = "connected") -> dict:
        """Return {nodes, links} for force-directed graph visualization.
        mode='connected': only entities that have at least one RELATION edge.
        mode='all': all entities including isolated ones.
        """
        if not self.is_connected():
            return {"nodes": [], "links": []}
        with self.driver.session() as session:
            if mode == "connected":
                records = session.run(
                    """
                    MATCH (e1:Entity)-[r:RELATION]->(e2:Entity)
                    RETURN e1.name AS source, e1.type AS source_type,
                           e1.aliases AS source_aliases,
                           r.type AS rel_type, r.confidence AS confidence,
                           e2.name AS target, e2.type AS target_type
                    LIMIT 800
                    """
                )
            else:
                records = session.run(
                    """
                    MATCH (e:Entity)
                    OPTIONAL MATCH (e)-[r:RELATION]->(e2:Entity)
                    RETURN e.name AS source, e.type AS source_type,
                           e.aliases AS source_aliases,
                           r.type AS rel_type, r.confidence AS confidence,
                           e2.name AS target, e2.type AS target_type
                    LIMIT 1000
                    """
                )
            nodes: dict[str, dict] = {}
            links: list[dict] = []
            for rec in records:
                src = rec["source"]
                if src and src not in nodes:
                    nodes[src] = {
                        "id": src,
                        "name": src,
                        "type": rec["source_type"] or "Unknown",
                        "aliases": rec["source_aliases"] or []
                    }
                tgt = rec["target"]
                if tgt:
                    if tgt not in nodes:
                        nodes[tgt] = {
                            "id": tgt,
                            "name": tgt,
                            "type": rec["target_type"] or "Unknown",
                            "aliases": []
                        }
                    if rec["rel_type"]:
                        links.append({
                            "source": src,
                            "target": tgt,
                            "label": rec["rel_type"],
                            "confidence": rec["confidence"] or 0.0
                        })
            return {"nodes": list(nodes.values()), "links": links}

    def count_doc_graph(self, doc_id: str) -> tuple[int, int]:
        """Return (unique_entities, unique_relations) actually stored in Neo4j for a doc."""
        if not self.is_connected():
            return 0, 0
        with self.driver.session() as session:
            r = session.run(
                """
                MATCH (e:Entity)-[:APPEARS_IN]->(c:Chunk {doc_id: $doc_id})
                WITH COLLECT(DISTINCT e) AS ents
                OPTIONAL MATCH (a:Entity)-[r:RELATION]->(b:Entity)
                WHERE a IN ents AND b IN ents
                RETURN SIZE(ents) AS entity_count, COUNT(DISTINCT r) AS rel_count
                """,
                doc_id=doc_id
            ).single()
        return (r["entity_count"] or 0, r["rel_count"] or 0) if r else (0, 0)

    # ── Debug ─────────────────────────────────────────────────────────────────

    def get_all_entities(self, doc_id: str | None = None) -> list[dict]:
        if not self.is_connected():
            return []
        with self.driver.session() as session:
            if doc_id:
                records = session.run(
                    """
                    MATCH (e:Entity)-[:APPEARS_IN]->(c:Chunk {doc_id: $doc_id})
                    RETURN DISTINCT e.name AS name, e.type AS type, e.aliases AS aliases
                    ORDER BY e.type, e.name
                    """,
                    doc_id=doc_id
                )
            else:
                records = session.run(
                    "MATCH (e:Entity) RETURN e.name AS name, e.type AS type, "
                    "e.aliases AS aliases ORDER BY e.type, e.name LIMIT 500"
                )
            return [
                {"name": r["name"], "type": r["type"], "aliases": r["aliases"] or []}
                for r in records
            ]

    def get_stats(self) -> dict:
        if not self.is_connected():
            return {}
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity) WITH count(e) AS entities
                MATCH (c:Chunk)  WITH entities, count(c) AS chunks
                MATCH ()-[r:RELATION]->() WITH entities, chunks, count(r) AS relations
                RETURN entities, chunks, relations
                """
            )
            rec = result.single()
            if rec:
                return {"entities": rec["entities"], "chunks": rec["chunks"], "relations": rec["relations"]}
            return {}


neo4j_service = Neo4jService()
