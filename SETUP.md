# Hướng dẫn cài đặt trên máy mới

Áp dụng cho Windows. Làm đúng thứ tự các bước dưới đây để tránh thiếu sót khi clone sang máy khác.

## 1. Cài phần mềm tiên quyết

| Phần mềm | Vì sao cần | Link |
|---|---|---|
| Git | Clone repo | https://git-scm.com/download/win |
| Miniconda | Tạo Python env tên `rag` mà `run.bat`/`control_panel.py` dùng | https://docs.conda.io/en/latest/miniconda.html |
| Node.js (LTS) | Chạy frontend (React + Vite) | https://nodejs.org/ |
| Docker Desktop | Chạy Qdrant, Neo4j, Gotenberg qua `docker-compose.yml` | https://www.docker.com/products/docker-desktop/ |
| LM Studio | Serve LLM local (OpenAI-compatible API ở cổng 1234) | https://lmstudio.ai/ |

Sau khi cài Miniconda/Docker Desktop, **khởi động lại Terminal hoặc máy** trước khi qua bước 2, để PATH được nạp lại.

Kiểm tra nhanh đã cài đúng chưa:

```powershell
git --version
conda --version
node --version
npm --version
docker --version
```

Nếu lệnh nào báo "không tìm thấy" / "not recognized" — phần mềm đó chưa cài đúng hoặc PATH chưa được nạp, quay lại cài/khởi động lại trước khi tiếp tục.

## 2. Clone repo

```powershell
git clone https://github.com/lekhai0123/Chatbot-RAG.git
cd DEMO
```

## 3. Tạo Python environment (`rag`)

```powershell
conda create -n rag python=3.10 -y
conda activate rag
```

### 3.1. Cài torch TRƯỚC (tuỳ máy có GPU NVIDIA hay không)

`torch` không nằm trong `requirements.txt` vì bản cài phụ thuộc máy có GPU (CUDA) hay không — phải tự chọn đúng lệnh.


- **Máy không có GPU NVIDIA hoặc không cần dùng GPU**:
  ```powershell
  pip install torch==2.7.1 torchvision==0.22.1
  ```
- **Máy có GPU NVIDIA, muốn dùng CUDA** (để reranker chạy nhanh hơn):
  ```powershell
  pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu118
  ```
  Kiểm tra GPU có nhận CUDA không: `nvidia-smi` (nếu lệnh này lỗi, máy không có driver GPU NVIDIA → dùng bản CPU ở trên).

Sau khi cài, kiểm tra `torch` và `torchvision` đã cùng build (cùng có hậu tố `+cu118` hoặc cùng không có):
```powershell
pip show torch torchvision
```

### 3.2. Cài các package còn lại

```powershell
pip install -r backend\requirements.txt
```

## 4. Tạo file cấu hình `backend\.env`

```powershell
copy backend\.env.example backend\.env
```

Mở `backend\.env` và chỉnh nếu cần (mặc định đã chạy được, xem mục 9 nếu máy yếu/ít VRAM).

## 5. Khởi động Qdrant, Neo4j, Gotenberg (Docker)

```powershell
docker compose up -d
```

Kiểm tra cả 3 container đã chạy: `docker compose ps`. Các cổng cần trống: `6333`, `6334` (Qdrant), `7474`, `7687` (Neo4j), `3000` (Gotenberg).

> `qdrant.exe` ở root chỉ là phương án dự phòng khi không có Docker (không có Neo4j/Gotenberg đi kèm → đồ thị tri thức và preview PPTX sẽ không hoạt động). Ưu tiên Docker.

## 6. Cài & chạy LM Studio (LLM)

1. Mở LM Studio, tải 1 model GGUF (ví dụ model nhỏ nếu máy yếu — xem mục 9).
2. Vào tab **Local Server**, load model đó, Start server ở cổng **1234**.
3. Copy đúng tên định danh model hiển thị trong LM Studio, dán vào `LMSTUDIO_MODEL` trong `backend\.env`.

## 7. Frontend

```powershell
cd frontend
npm install
cd ..
```

## 8. Chạy toàn bộ ứng dụng

```powershell
run.bat
```

`run.bat` sẽ tự kiểm tra Conda, conda env `rag`, file `backend\.env` — nếu thiếu gì sẽ báo rõ và dừng lại thay vì lỗi khó hiểu. Sau đó mở Control Panel (Tkinter) tự khởi động Qdrant/Neo4j/Gotenberg (Docker), backend (FastAPI :8000), frontend (Vite :5173), và mở trình duyệt tới `http://localhost:5173`.

Lần chạy đầu tiên, backend sẽ tự tải 2 model từ HuggingFace vào `backend\models\` nếu chưa có:
- `BAAI/bge-m3` (~2.2GB) — embedding, luôn cần.
- `BAAI/bge-reranker-v2-m3` (~2.2GB) — chỉ tải nếu `RERANKER_ENABLED=true`.

→ Cần ít nhất ~5GB dung lượng trống + kết nối Internet ổn định cho lần chạy đầu.

---

## 9. Máy yếu / ít VRAM — chỉnh gì trong `backend\.env`

| Vấn đề | Cách xử lý | Ghi chú |
|---|---|---|
| LLM quá nặng | Trong LM Studio, tải model GGUF nhẹ hơn (ít tham số hơn hoặc quantize cao hơn, ví dụ Q4 thay Q8), rồi sửa `LMSTUDIO_MODEL` khớp tên model đó | Không cần sửa code — `llm_service.py` chỉ truyền thẳng tên model vào API call của LM Studio |
| Reranker chiếm VRAM | Đặt `RERANKER_ENABLED=false` | Khi `false`, model reranker **không bao giờ được load** vào RAM/VRAM (đã kiểm tra trong `rag_service.py`) — tắt hoàn toàn, không tốn tài nguyên |
| Muốn vẫn rerank nhưng không có GPU | Đặt `RERANKER_DEVICE=cpu` | Chạy được nhưng chậm hơn `cuda`. Nếu để `cuda` mà máy không có GPU, code tự fallback về `cpu`, không bị lỗi |
| Embedding cũng nặng | Giữ `EMBEDDING_DEVICE=cpu` (mặc định) | Model `bge-m3` chạy ổn trên CPU, không cần GPU |

Tóm lại với máy cấu hình thấp: `RERANKER_ENABLED=false`, `EMBEDDING_DEVICE=cpu`, chọn LLM nhẹ trong LM Studio — không cần sửa code.

## 10. Trước khi triển khai thật ở doanh nghiệp — checklist

- [ ] Đã chạy thử toàn bộ flow này một lần trên máy thử nghiệm (không phải máy dev gốc) để chắc chắn không thiếu bước.
- [ ] Đã xác nhận cấu hình GPU/CPU của máy triển khai thật, chọn đúng lệnh cài `torch` (mục 3.1) và `RERANKER_ENABLED`/`RERANKER_DEVICE` (mục 9) tương ứng.
- [ ] Đã quyết định model LLM dùng trong LM Studio phù hợp với VRAM máy thật.
- [ ] Đã kiểm tra các cổng `6333/6334/7474/7687/3000/8000/5173/1234` không bị chiếm hoặc bị firewall chặn trên máy thật.
- [ ] Đã backup/triển khai dữ liệu cần giữ (nếu có): `backend\data\app.db`, `qdrant_storage\`, `neo4j_data\` — các thư mục này không nằm trong git, phải copy/migrate riêng nếu cần dữ liệu cũ.

## Troubleshooting nhanh

| Thông báo lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| `[LOI] Khong tim thay Conda` | Chưa cài Miniconda hoặc chưa mở lại Terminal sau khi cài | Cài Miniconda, mở Terminal mới |
| `[LOI] Chua co conda environment "rag"` | Chưa làm bước 3 | Làm lại mục 3 |
| `[LOI] Chua co file backend\.env` | Chưa làm bước 4 | `copy backend\.env.example backend\.env` |
| `[Frontend] Khong tim thay npm` | Chưa cài Node.js | Cài Node.js LTS |
| `[Frontend] Chua co node_modules` | Chưa chạy `npm install` | Làm lại mục 7 |
| `docker compose up -d thất bại` | Docker Desktop chưa chạy, hoặc cổng bị chiếm | Mở Docker Desktop, hoặc đổi cổng trong `docker-compose.yml` |
| Backend chạy nhưng trả lỗi gọi LLM | LM Studio chưa Start server, hoặc `LMSTUDIO_MODEL` không khớp tên model đang load | Kiểm tra mục 6 |
