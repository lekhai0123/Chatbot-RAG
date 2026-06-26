import json
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app import database

router = APIRouter(prefix="/api/chat", tags=["Chat"])


class ChatRequest(BaseModel):
    question: str
    top_k: int | None = None
    session_id: str | None = None


class SessionCreateRequest(BaseModel):
    title: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_or_create_session(session_id: str | None) -> str:
    with database.get_conn() as conn:
        if session_id:
            row = conn.execute(
                "SELECT session_id FROM chat_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row:
                return session_id
        sid = str(uuid4())
        conn.execute(
            "INSERT INTO chat_sessions (session_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (sid, "Cuộc trò chuyện mới", _now(), _now())
        )
        return sid


def _touch_session(conn, session_id: str, title: str | None = None):
    now = _now()
    if title:
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ?, title = ? WHERE session_id = ?",
            (now, title, session_id)
        )
    else:
        conn.execute(
            "UPDATE chat_sessions SET updated_at = ? WHERE session_id = ?",
            (now, session_id)
        )


@router.post("")
def chat(request: ChatRequest):
    from app.services.rag_service import rag_service
    from app.services.llm_service import LLMUnavailableError

    session_id = _get_or_create_session(request.session_id)
    try:
        result = rag_service.chat(question=request.question, top_k=request.top_k)
    except LLMUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))

    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM chat_messages WHERE session_id = ?", (session_id,)
        ).fetchone()
        is_first = row["cnt"] == 0

        conn.execute(
            "INSERT INTO chat_messages (session_id, role, content, sources, metrics, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "user", request.question, "[]", "{}", _now())
        )
        conn.execute(
            "INSERT INTO chat_messages (session_id, role, content, sources, metrics, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "assistant", result["answer"],
             json.dumps(result.get("sources", []), ensure_ascii=False),
             json.dumps(result.get("metrics", {})),
             _now())
        )
        _touch_session(conn, session_id, request.question[:60] if is_first else None)

    return {**result, "session_id": session_id}


@router.post("/stream")
def chat_stream(request: ChatRequest):
    from app.services.rag_service import rag_service
    from app.services.llm_service import llm_service, LLMUnavailableError

    t_start = time.perf_counter()
    session_id = _get_or_create_session(request.session_id)
    sources = rag_service.retrieve(request.question, request.top_k)
    t_retrieve = time.perf_counter()

    context = "\n\n".join(
        f"[Nguồn {i + 1} | {s['file_name']} | chunk {s['chunk_id']}]\n{s['text']}"
        for i, s in enumerate(sources)
    ) if sources else ""

    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM chat_messages WHERE session_id = ?", (session_id,)
        ).fetchone()
        is_first = row["cnt"] == 0
        conn.execute(
            "INSERT INTO chat_messages (session_id, role, content, sources, metrics, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "user", request.question, "[]", "{}", _now())
        )
        _touch_session(conn, session_id, request.question[:60] if is_first else None)

    def event_stream():
        meta = {"type": "meta", "session_id": session_id, "sources": sources}
        yield f"data: {json.dumps(meta, ensure_ascii=False)}\n\n"

        if not context.strip():
            no_info = "Tôi chưa tìm thấy thông tin này trong tài liệu."
            yield f"data: {json.dumps({'type': 'token', 'content': no_info}, ensure_ascii=False)}\n\n"
            with database.get_conn() as conn:
                conn.execute(
                    "INSERT INTO chat_messages (session_id, role, content, sources, metrics, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (session_id, "assistant", no_info,
                     json.dumps([], ensure_ascii=False),
                     json.dumps({"llm_time_sec": 0}),
                     _now())
                )
            yield f"data: {json.dumps({'type': 'done', 'metrics': {'llm_time_sec': 0}}, ensure_ascii=False)}\n\n"
            return

        tokens = []
        llm_time = 0.0
        try:
            for token, elapsed in llm_service.generate_stream(request.question, context):
                if elapsed is not None:
                    llm_time = elapsed
                elif token:
                    tokens.append(token)
                    yield f"data: {json.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"
        except LLMUnavailableError as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
            return

        total_time = time.perf_counter() - t_start
        print(
            f"[CHAT] retrieve={t_retrieve - t_start:.2f}s "
            f"llm={llm_time:.2f}s "
            f"total={total_time:.2f}s",
            flush=True
        )

        full_answer = "".join(tokens)
        metrics = {
            "llm_time_sec": round(llm_time, 2),
            "retrieve_time_sec": round(t_retrieve - t_start, 2),
            "total_time_sec": round(total_time, 2),
        }
        with database.get_conn() as conn:
            conn.execute(
                "INSERT INTO chat_messages (session_id, role, content, sources, metrics, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, "assistant", full_answer,
                 json.dumps(sources, ensure_ascii=False),
                 json.dumps(metrics),
                 _now())
            )
        yield f"data: {json.dumps({'type': 'done', 'metrics': metrics}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.get("/sessions")
def list_sessions():
    with database.get_conn() as conn:
        rows = conn.execute(
            "SELECT session_id, title, created_at, updated_at FROM chat_sessions "
            "ORDER BY updated_at DESC"
        ).fetchall()
    return {"sessions": [dict(r) for r in rows]}


@router.post("/sessions")
def create_session(req: SessionCreateRequest | None = None):
    sid = str(uuid4())
    title = (req.title if req else None) or "Cuộc trò chuyện mới"
    with database.get_conn() as conn:
        conn.execute(
            "INSERT INTO chat_sessions (session_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (sid, title, _now(), _now())
        )
    return {"session_id": sid, "title": title}


@router.get("/sessions/{session_id}")
def get_session(session_id: str):
    with database.get_conn() as conn:
        session = conn.execute(
            "SELECT session_id, title, created_at, updated_at FROM chat_sessions WHERE session_id = ?",
            (session_id,)
        ).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        messages = conn.execute(
            "SELECT id, role, content, sources, metrics, created_at "
            "FROM chat_messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,)
        ).fetchall()

    def _parse(m):
        d = dict(m)
        d["sources"] = json.loads(d["sources"] or "[]")
        d["metrics"] = json.loads(d["metrics"] or "{}")
        return d

    return {**dict(session), "messages": [_parse(m) for m in messages]}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    with database.get_conn() as conn:
        conn.execute("DELETE FROM chat_sessions WHERE session_id = ?", (session_id,))
    return {"deleted": True, "session_id": session_id}
