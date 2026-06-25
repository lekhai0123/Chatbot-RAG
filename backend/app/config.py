from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "RAG Chatbot Demo"
    frontend_origin: str = "http://localhost:5173"

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "rag_documents"

    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024
    embedding_device: str = "cpu"
    embedding_use_fp16: bool = False
    embedding_batch_size: int = 2
    embedding_max_length: int = 2048

    lmstudio_base_url: str = "http://localhost:1234/v1"
    lmstudio_api_key: str = "lm-studio"
    lmstudio_model: str = "gemma-4-E2B-it-GGUF"

    chunk_size: int = 1800
    chunk_overlap: int = 150
    top_k: int = 5

    reranker_enabled: bool = False
    reranker_model: str = "./models/bge-reranker-v2-m3"
    reranker_device: str = "cpu"
    reranker_use_fp16: bool = False
    reranker_fetch_multiplier: int = 6
    reranker_batch_size: int = 8
    reranker_max_length: int = 512

    document_parser: str = "fast"

    neo4j_url: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "rag_password"
    graph_enabled: bool = True
    graph_confidence_threshold: float = 0.3
    # Skip graph when top vector score >= this value (0.0 = never skip)
    graph_vector_threshold: float = 0.0

    db_path: str = "./data/app.db"
    uploads_dir: str = "./uploads"

    gotenberg_url: str = "http://localhost:3000"

    class Config:
        env_file = ".env"


settings = Settings()