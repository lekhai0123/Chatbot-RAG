# 🏥 Chatbot RAG — Hỗ trợ Tra cứu Tài liệu Y tế

> Hệ thống hỏi-đáp tự động dựa trên tài liệu nội bộ, ứng dụng kỹ thuật Retrieval-Augmented Generation (RAG) kết hợp đồ thị tri thức, phục vụ Bệnh viện Nhi Đồng II.

---

## 📋 Tóm tắt

Hệ thống cho phép nhân viên y tế đặt câu hỏi bằng ngôn ngữ tự nhiên và nhận câu trả lời trích dẫn trực tiếp từ kho tài liệu nội bộ (hồ sơ bệnh án, quy trình lâm sàng, kết quả xét nghiệm, v.v.). Toàn bộ xử lý diễn ra cục bộ — không có dữ liệu bệnh nhân nào rời khỏi máy chủ nội bộ.

Điểm nổi bật về kỹ thuật:
- **Tìm kiếm lai (Hybrid Retrieval)**: kết hợp tìm kiếm vector (Qdrant) và truy vấn đồ thị tri thức (Neo4j) chạy song song.
- **Reranking hai giai đoạn**: dùng `bge-reranker-v2-m3` để sắp xếp lại kết quả theo độ liên quan trước khi đưa vào LLM.
- **LLM hoàn toàn cục bộ**: qua LM Studio — không cần kết nối Internet khi vận hành.
- **Trích xuất đồ thị tri thức tự động**: LLM phân tích từng chunk, nhận diện thực thể y tế và mối quan hệ, lưu vào Neo4j để tăng cường khả năng tìm kiếm ngữ nghĩa.
- **Trả lời có trích nguồn**: mỗi câu trả lời đi kèm danh sách chunk gốc đã dùng làm căn cứ.

---

## 🏗️ Kiến trúc hệ thống

![Kiến trúc hệ thống](diagram/1.png)

### Luồng Ingest

![Luồng Ingest](diagram/2.png)

### Luồng Retrieve & Chat

![Luồng Retrieve & Chat](diagram/3.png)

---

## ✨ Tính năng

| Tính năng | Mô tả |
|-----------|-------|
| Đa định dạng | Nhận PDF, DOCX, PPTX, PNG/JPG (OCR tự động) |
| Tìm kiếm lai | Vector (ngữ nghĩa) + Đồ thị (thực thể y tế) kết hợp |
| Reranking | `bge-reranker-v2-m3` sắp xếp lại candidate trước khi trả lời |
| Trả lời luồng | Streaming SSE — token xuất hiện ngay lập tức |
| Trích nguồn | Hiển thị chunk gốc, tên file, chunk ID cho từng câu trả lời |
| Đồ thị tri thức | Thực thể và quan hệ y tế được trực quan hóa trên giao diện |
| Quản lý tài liệu | Upload, xem preview (PPTX→PDF qua Gotenberg), xóa mềm |
| Lịch sử chat | Session-based, lưu vào SQLite, khôi phục sau khi reload |
| Hoàn toàn offline | LLM, embedding, reranker đều chạy cục bộ — không cần cloud |

---

## 🛠️ Công nghệ sử dụng

| Thành phần | Công nghệ | Phiên bản |
|-----------|-----------|-----------|
| Backend API | FastAPI + Uvicorn | 0.136.1 |
| Frontend | React + Vite | — |
| Vector DB | Qdrant | (Docker image) |
| Graph DB | Neo4j | 5 (Docker image) |
| Document preview | Gotenberg | 8 (Docker image) |
| Embedding | BAAI/bge-m3 (FlagEmbedding) | ~2.2 GB |
| Reranker | BAAI/bge-reranker-v2-m3 | ~2.2 GB |
| LLM | LM Studio (GGUF model, OpenAI API) | — |
| OCR / Parse | Docling, EasyOCR, pypdf, python-docx | — |
| Runtime | Python 3.10, Node.js LTS | — |
| Infra | Docker Compose, Conda | — |

---

## 💻 Yêu cầu hệ thống

| Cấu hình | Tối thiểu | Khuyến nghị |
|----------|-----------|-------------|
| RAM | 8 GB | 16 GB+ |
| Dung lượng | 10 GB trống | 20 GB+ |
| GPU | Không bắt buộc | NVIDIA GPU (CUDA) giúp embedding + reranker nhanh hơn |
| OS | Windows 10/11 | Windows 10/11 |

**Phần mềm bắt buộc**: Git, Miniconda, Node.js LTS, Docker Desktop, LM Studio.

---

## ⚡ Cài đặt nhanh

> Xem **[SETUP.md](SETUP.md)** để có hướng dẫn chi tiết từng bước, bao gồm cài đặt cho máy yếu/ít VRAM và checklist trước khi triển khai thật.

```powershell
# 1. Clone
git clone https://github.com/lekhai0123/Chatbot-RAG.git
cd DEMO

# 2. Tạo Python environment
conda create -n rag python=3.10 -y
conda activate rag

# 3. Cài torch (CPU)
pip install torch==2.7.1 torchvision==0.22.1

# 4. Cài các package còn lại
pip install -r backend\requirements.txt

# 5. Cấu hình
copy backend\.env.example backend\.env
# Mở backend\.env, chỉnh LMSTUDIO_MODEL khớp model đang load trong LM Studio

# 6. Khởi động dịch vụ Docker
docker compose up -d

# 7. Cài frontend
cd frontend && npm install && cd ..

# 8. Mở LM Studio, load model GGUF, Start server cổng 1234

# 9. Chạy toàn bộ ứng dụng
run.bat
```

Lần chạy đầu, backend tự tải `bge-m3` (~2.2 GB) và `bge-reranker-v2-m3` (~2.2 GB) từ HuggingFace. Cần kết nối Internet và ~5 GB trống.

---

## ⚙️ Cấu hình (`backend\.env`)

| Biến | Mặc định | Mô tả |
|------|---------|-------|
| `LMSTUDIO_MODEL` | `gemma-4-e2b-it` | Tên model đang load trong LM Studio (phải khớp chính xác) |
| `EMBEDDING_MODEL` | `./models/bge-m3` | Đường dẫn tới model embedding (tự tải nếu chưa có) |
| `EMBEDDING_DEVICE` | `cpu` | `cpu` hoặc `cuda` |
| `RERANKER_ENABLED` | `true` | `false` để tắt hẳn reranker (tiết kiệm VRAM trên máy yếu) |
| `RERANKER_DEVICE` | `cuda` | `cpu` hoặc `cuda` |
| `CHUNK_SIZE` | `1200` | Kích thước chunk (ký tự) |
| `CHUNK_OVERLAP` | `250` | Độ chồng lấp giữa các chunk |
| `TOP_K` | `5` | Số chunk tối đa trả về sau retrieval |
| `GRAPH_ENABLED` | `true` | Bật/tắt tìm kiếm qua đồ thị tri thức Neo4j |
| `GRAPH_VECTOR_THRESHOLD` | `0.82` | Nếu điểm vector cao hơn ngưỡng này, bỏ qua bước graph |
| `DOCUMENT_PARSER` | `fast` | `fast` (pypdf/docx/pptx) hoặc `ocr` (Docling OCR) |

---

## 📁 Cấu trúc dự án

```
DEMO/
├── backend/
│   ├── app/
│   │   ├── api/              # Route handlers (chat, documents, graph, health, retrieve)
│   │   ├── services/         # Business logic
│   │   │   ├── rag_service.py          # Orchestrate ingest + retrieve + chat
│   │   │   ├── llm_service.py          # LM Studio client, entity extraction, reranking
│   │   │   ├── embedding_service.py    # bge-m3 embedding
│   │   │   ├── reranker_service.py     # bge-reranker-v2-m3
│   │   │   ├── qdrant_service.py       # Vector store operations
│   │   │   ├── neo4j_service.py        # Graph DB operations
│   │   │   ├── graph_extraction_service.py  # Background entity/relation extraction
│   │   │   ├── chunking_service.py     # Text chunking
│   │   │   ├── document_service.py     # File parsing (PDF/DOCX/PPTX/OCR)
│   │   │   └── gotenberg_service.py    # PPTX→PDF preview
│   │   ├── schemas/          # Pydantic request/response models
│   │   ├── config.py         # Settings from .env
│   │   ├── database.py       # SQLite (sessions, messages, documents, graph_jobs)
│   │   ├── vocab.py          # Medical entity/relation type vocabulary
│   │   └── main.py           # FastAPI app, startup model loading
│   ├── models/               # Downloaded HuggingFace models (gitignored)
│   ├── uploads/              # Uploaded files (gitignored)
│   ├── data/                 # SQLite DB (gitignored)
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── src/
│       ├── components/
│       │   ├── ChatPanel.jsx       # Chat UI với streaming SSE
│       │   ├── DocumentPanel.jsx   # Quản lý tài liệu
│       │   ├── DocumentViewer.jsx  # Preview tài liệu
│       │   ├── GraphPanel.jsx      # Trực quan hóa đồ thị tri thức
│       │   └── SourceList.jsx      # Danh sách nguồn trích dẫn
│       └── api/client.js
├── docker-compose.yml        # Qdrant, Neo4j, Gotenberg
├── run.bat                   # Khởi động toàn bộ ứng dụng
├── control_panel.py          # Tkinter control panel
├── SETUP.md                  # Hướng dẫn cài đặt chi tiết
└── qdrant_storage/           # Dữ liệu Qdrant (gitignored)
```

---

## 🔌 API Endpoints

| Method | Endpoint | Mô tả |
|--------|----------|-------|
| `POST` | `/api/documents/upload` | Upload và ingest tài liệu |
| `GET` | `/api/documents` | Danh sách tài liệu đã ingest |
| `DELETE` | `/api/documents/{doc_id}` | Xóa tài liệu (soft-delete + xóa vector + graph) |
| `POST` | `/api/chat/stream` | Chat streaming (SSE) — endpoint chính |
| `POST` | `/api/chat` | Chat đồng bộ (non-streaming) |
| `GET` | `/api/chat/sessions` | Danh sách session chat |
| `GET` | `/api/chat/sessions/{id}` | Lịch sử tin nhắn của một session |
| `DELETE` | `/api/chat/sessions/{id}` | Xóa session |
| `GET` | `/api/retrieve` | Tìm kiếm chunk thuần (không qua LLM) |
| `GET` | `/api/graph/status` | Trạng thái tiến trình trích xuất đồ thị |
| `GET` | `/api/health` | Health check |

---

## ⚠️ Lưu ý vận hành

- **Máy yếu / ít VRAM**: đặt `RERANKER_ENABLED=false` và chọn model GGUF nhỏ hơn trong LM Studio. Xem mục 9 trong [SETUP.md](SETUP.md).
- **Dữ liệu không có trong git**: `backend/data/app.db`, `qdrant_storage/`, `neo4j_data/`, `backend/uploads/` — phải sao lưu/di chuyển thủ công khi chuyển máy.
- **Prompt template LM Studio**: mỗi model GGUF yêu cầu đúng chat template. Chọn sai template khiến model sinh output hỏng dù không có lỗi kết nối.

---

## 👤 Tác giả

**Lê Thanh Khải** — Sinh viên thực tập, Khoa Công nghệ Thông tin  
Trường Đại học Tài nguyên và Môi trường TP.HCM  
Email: 1150080020@sv.hcmunre.edu.vn  
GitHub: [lekhai0123](https://github.com/lekhai0123)
