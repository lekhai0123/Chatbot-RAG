import os
import threading
import torch
import numpy as np
from app.config import settings


class RerankerService:
    def __init__(self):
        self.model = None
        self.tokenizer = None
        self.lock = threading.Lock()
        self.device = None

    def resolve_device(self) -> str:
        requested = settings.reranker_device.lower().strip()
        if requested == "cuda" and torch.cuda.is_available():
            return "cuda"
        return "cpu"

    def _ensure_model_downloaded(self) -> str:
        local_path = settings.reranker_model
        abs_path = os.path.abspath(local_path)

        if os.path.isdir(abs_path) and os.listdir(abs_path):
            print(f"[RERANKER] local model found at {abs_path}", flush=True)
            return abs_path

        hf_repo_id = "BAAI/bge-reranker-v2-m3"
        print(f"[RERANKER] downloading {hf_repo_id} to {abs_path}...", flush=True)

        from huggingface_hub import snapshot_download

        os.makedirs(abs_path, exist_ok=True)
        snapshot_download(
            repo_id=hf_repo_id,
            local_dir=abs_path,
            ignore_patterns=["*.msgpack", "*.h5", "flax_model*", "tf_model*", "rust_model*"],
        )
        print("[RERANKER] download complete", flush=True)
        return abs_path

    def get_model(self):
        if self.model is not None:
            return self.model, self.tokenizer

        with self.lock:
            if self.model is not None:
                return self.model, self.tokenizer

            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            self.device = self.resolve_device()
            use_fp16 = settings.reranker_use_fp16 if self.device == "cuda" else False
            model_path = self._ensure_model_downloaded()

            print(
                f"[RERANKER] loading model={model_path}, device={self.device}, use_fp16={use_fp16}",
                flush=True
            )

            if torch.cuda.is_available():
                print(
                    f"[CUDA] before_reranker_load_allocated="
                    f"{torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB",
                    flush=True
                )

            self.tokenizer = AutoTokenizer.from_pretrained(model_path)
            self.model = AutoModelForSequenceClassification.from_pretrained(model_path)

            if use_fp16:
                self.model = self.model.half()

            self.model = self.model.to(self.device)
            self.model.eval()

            print("[RERANKER] model loaded", flush=True)

            if self.device == "cuda":
                torch.cuda.synchronize()
                print(
                    f"[CUDA] after_reranker_load_allocated="
                    f"{torch.cuda.memory_allocated(0) / 1024 / 1024:.2f} MB",
                    flush=True
                )

            return self.model, self.tokenizer

    def warmup(self):
        model, tokenizer = self.get_model()

        with torch.no_grad():
            inputs = tokenizer(
                "warmup query",
                "warmup passage",
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=512,
            ).to(self.device)
            model(**inputs)

        if self.device == "cuda":
            torch.cuda.synchronize()

        print("[RERANKER] warmup done", flush=True)

    def rerank(self, query: str, candidates: list[dict]) -> list[dict]:
        if not candidates:
            return []

        model, tokenizer = self.get_model()
        texts = [c["text"] for c in candidates]
        all_scores = []

        with self.lock, torch.no_grad():
            for i in range(0, len(texts), settings.reranker_batch_size):
                batch_texts = texts[i:i + settings.reranker_batch_size]

                inputs = tokenizer(
                    [query] * len(batch_texts),
                    batch_texts,
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                    max_length=settings.reranker_max_length,
                ).to(self.device)

                logits = model(**inputs, return_dict=True).logits.view(-1).float()
                scores = torch.sigmoid(logits).cpu().numpy()
                all_scores.extend(scores.tolist())

            if self.device == "cuda":
                torch.cuda.synchronize()

        scored = []
        for candidate, score in zip(candidates, all_scores):
            entry = dict(candidate)
            entry["rerank_score"] = round(float(score), 6)
            scored.append(entry)

        scored.sort(key=lambda x: x["rerank_score"], reverse=True)
        return scored


reranker_service = RerankerService()
