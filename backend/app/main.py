import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api.health import router as health_router
from app.api.documents import router as documents_router
from app.api.retrieve import router as retrieve_router
from app.api.chat import router as chat_router
from app.api.graph import router as graph_router
from app import database


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.configure(settings.db_path, settings.uploads_dir)
    database.init_db()
    print("[STARTUP] database ready", flush=True)

    from app.services.embedding_service import embedding_service
    from app.services.reranker_service import reranker_service

    def _load_embedding():
        t0 = time.perf_counter()
        print("[STARTUP] loading embedding model...", flush=True)
        embedding_service.warmup()
        print(f"[STARTUP] embedding model ready ({time.perf_counter()-t0:.1f}s)", flush=True)

    def _load_reranker():
        if not settings.reranker_enabled:
            return
        t0 = time.perf_counter()
        print("[STARTUP] loading reranker model...", flush=True)
        reranker_service.warmup()
        print(f"[STARTUP] reranker model ready ({time.perf_counter()-t0:.1f}s)", flush=True)

    # Pre-import shared libraries in the main thread to avoid Python import-lock
    # races when both worker threads try to import transformers simultaneously.
    import transformers  # noqa: F401
    try:
        import FlagEmbedding  # noqa: F401
    except Exception:
        pass

    t_startup = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(_load_embedding), executor.submit(_load_reranker)]
        for f in futures:
            f.result()
    print(f"[STARTUP] all models ready ({time.perf_counter()-t_startup:.1f}s total)", flush=True)

    yield

    print("[SHUTDOWN] app stopped", flush=True)


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.include_router(health_router)
app.include_router(documents_router)
app.include_router(retrieve_router)
app.include_router(chat_router)
app.include_router(graph_router)
