import os
import threading
import numpy as np
import torch
import torch.nn as nn
from app.config import settings


class EmbeddingService:
    def __init__(self):
        self.model = None
        self.lock = threading.Lock()
        self.device = None

    def resolve_device(self):
        requested_device = settings.embedding_device.lower().strip()

        if requested_device == "cuda" and torch.cuda.is_available():
            return "cuda"

        return "cpu"

    def _ensure_model_downloaded(self) -> str:
        local_path = settings.embedding_model
        abs_path = os.path.abspath(local_path)

        if os.path.isdir(abs_path) and os.listdir(abs_path):
            print(f"[EMBEDDING] local model found at {abs_path}", flush=True)
            return abs_path

        hf_repo_id = "BAAI/bge-m3"
        print(f"[EMBEDDING] downloading {hf_repo_id} to {abs_path}...", flush=True)

        from huggingface_hub import snapshot_download

        os.makedirs(abs_path, exist_ok=True)
        snapshot_download(
            repo_id=hf_repo_id,
            local_dir=abs_path,
            ignore_patterns=["*.msgpack", "*.h5", "flax_model*", "tf_model*", "rust_model*"],
        )
        print("[EMBEDDING] download complete", flush=True)
        return abs_path

    def get_model(self):
        if self.model is not None:
            return self.model

        with self.lock:
            if self.model is not None:
                return self.model

            from FlagEmbedding import BGEM3FlagModel

            self.device = self.resolve_device()
            use_fp16 = settings.embedding_use_fp16 if self.device == "cuda" else False

            print(f"[CUDA] available={torch.cuda.is_available()}", flush=True)
            print(f"[CUDA] device_count={torch.cuda.device_count()}", flush=True)

            if torch.cuda.is_available():
                print(f"[CUDA] device_name={torch.cuda.get_device_name(0)}", flush=True)
                print(f"[CUDA] before_load_allocated={torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB", flush=True)
                print(f"[CUDA] before_load_reserved={torch.cuda.memory_reserved(0) / 1024 / 1024:.2f} MB", flush=True)

            model_path = self._ensure_model_downloaded()

            print(
                f"[EMBEDDING] loading model={model_path}, device={self.device}, use_fp16={use_fp16}",
                flush=True
            )

            self.model = BGEM3FlagModel(
                model_path,
                use_fp16=use_fp16,
                device=self.device
            )

            print("[EMBEDDING] model loaded", flush=True)

            if self.device == "cpu":
                self._force_cpu(self.model)

            if torch.cuda.is_available():
                torch.cuda.synchronize()
                print(f"[CUDA] after_embedding_load_allocated={torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB", flush=True)

            if torch.cuda.is_available():
                torch.cuda.synchronize()
                print(f"[CUDA] after_embedding_load_allocated={torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB", flush=True)

            return self.model

    def _force_cpu(self, obj, _visited=None):
        """Recursively move all nn.Module sub-objects to CPU and patch device attrs."""
        if _visited is None:
            _visited = set()
        if id(obj) in _visited:
            return
        _visited.add(id(obj))

        if isinstance(obj, nn.Module):
            obj.cpu()

        # Patch device attribute if present and settable
        if hasattr(obj, 'device') and not isinstance(getattr(obj, 'device'), property):
            try:
                obj.device = torch.device("cpu")
            except (AttributeError, TypeError):
                pass

        # Recurse into plain-object attributes (avoid torch/python builtins)
        try:
            attrs = vars(obj)
        except TypeError:
            return
        for attr_val in attrs.values():
            if attr_val is None or isinstance(attr_val, (str, int, float, bool, bytes)):
                continue
            if isinstance(attr_val, nn.Module) or hasattr(attr_val, 'device'):
                self._force_cpu(attr_val, _visited)

        print("[EMBEDDING] force-cpu pass done", flush=True)

    def warmup(self):
        model = self.get_model()

        output = model.encode(
            ["warmup"],
            batch_size=1,
            max_length=512
        )

        # encode() may have moved model to CUDA internally — force back
        if self.device == "cpu":
            self._force_cpu(model)
            torch.cuda.empty_cache()

        if torch.cuda.is_available():
            torch.cuda.synchronize()
            print(f"[CUDA] after_warmup_allocated={torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB", flush=True)

        print(f"[EMBEDDING] warmup done, shape={output['dense_vecs'].shape}", flush=True)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        model = self.get_model()

        with self.lock:
            output = model.encode(
                texts,
                batch_size=settings.embedding_batch_size,
                max_length=settings.embedding_max_length
            )
            if self.device == "cuda":
                torch.cuda.synchronize()

        vectors = output["dense_vecs"]
        vectors = np.asarray(vectors, dtype=np.float32)
        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


embedding_service = EmbeddingService()