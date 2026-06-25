import { useEffect, useState } from "react";
import {
  getDocuments, getTrash, ingestText, uploadDocument,
  deleteDocument, restoreDocument, permanentDeleteDocument, resetAllDocuments
} from "../api/client";

const BASE_URL = "http://localhost:8000";

const FORMAT_COLORS = {
  pdf:"#e45", json:"#f90", csv:"#0b9",
  docx:"#48f", pptx:"#f60", txt:"#8af", md:"#a8f",
};

function getExt(name) { return (name || "").toLowerCase().split(".").pop(); }

async function downloadFile(docId, fileName) {
  const res = await fetch(`${BASE_URL}/api/documents/${docId}/file`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = fileName; a.click();
  URL.revokeObjectURL(url);
}

// ── Confirm dialog ─────────────────────────────────────────────────────────

function ConfirmDialog({
  title, message, confirmLabel = "Xác nhận", danger = false,
  busy = false, busyLabel = "Đang xử lý…", onConfirm, onCancel,
}) {
  return (
    <div className="confirm-overlay">
      <div className="confirm-box">
        <h4 className="confirm-title">{title}</h4>
        <p className="confirm-msg">{message}</p>
        <div className="confirm-actions">
          <button className="btn-secondary" onClick={onCancel} disabled={busy}>Huỷ</button>
          <button className={danger ? "btn-danger" : "btn-primary"} onClick={onConfirm} disabled={busy}>
            {busy ? (<><span className="btn-spinner" />{busyLabel}</>) : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Ingest progress stepper ────────────────────────────────────────────────

const STEPS = ["Đọc & phân tích", "Chia chunks", "Embedding", "Lưu trữ"];

function IngestProgress({ progress, startTime, parser }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - startTime) / 1000)), 500);
    return () => clearInterval(id);
  }, [startTime]);

  // OCR (docling) has no incremental signal during the request — parsing alone
  // dominates total time (70-200s+ on scanned docs), so keep step 0 active the
  // whole time instead of the fast-parser heuristic jumping to "Embedding" at 2s.
  const isOcr = parser === "docling";
  const activeStep = isOcr ? 0 : (elapsed < 1 ? 0 : elapsed < 2 ? 1 : 2);
  const pct = progress && progress.total > 1
    ? Math.round((progress.current - 1) / progress.total * 100) : 0;

  return (
    <div className="ingest-progress">
      {progress && progress.total > 1 && (
        <>
          <div className="ingest-multi-label">
            File {progress.current}/{progress.total}: <em>{progress.name}</em>
          </div>
          <div className="ingest-bar-wrap">
            <div className="ingest-bar" style={{ width: `${pct}%` }} />
          </div>
        </>
      )}
      <div className="ingest-steps">
        {STEPS.map((s, i) => (
          <div key={i} className={`ingest-step${i < activeStep ? " done" : i === activeStep ? " active" : ""}`}>
            <span className="ingest-step-dot" />
            <span className="ingest-step-label">{s}</span>
          </div>
        ))}
      </div>
      <div className="ingest-elapsed">
        {elapsed}s đã trôi qua
        {isOcr && " — OCR tài liệu scan có thể mất 1-3 phút, vui lòng chờ…"}
      </div>
    </div>
  );
}

// ── Trash panel ────────────────────────────────────────────────────────────

function TrashPanel({ onRestored }) {
  const [items, setItems] = useState(null);
  const [confirm, setConfirm] = useState(null); // { type, doc }
  const [busy, setBusy] = useState({});

  const load = () => getTrash().then((d) => setItems(d.items || [])).catch(() => setItems([]));
  useEffect(() => { load(); }, []);

  const handleRestore = async (doc) => {
    setBusy((b) => ({ ...b, [doc.doc_id]: "restore" }));
    try {
      await restoreDocument(doc.doc_id);
      await load();
      onRestored?.();
    } finally {
      setBusy((b) => ({ ...b, [doc.doc_id]: null }));
    }
  };

  const handlePermanent = async (doc) => {
    setBusy((b) => ({ ...b, [doc.doc_id]: "del" }));
    try {
      await permanentDeleteDocument(doc.doc_id);
      await load();
    } finally {
      setBusy((b) => ({ ...b, [doc.doc_id]: null }));
    }
    setConfirm(null);
  };

  if (!items) return <div className="small-muted">Đang tải thùng rác…</div>;

  return (
    <div className="trash-panel">
      {confirm && (
        <ConfirmDialog
          title="Xóa vĩnh viễn"
          message={`"${confirm.doc.file_name}" sẽ bị xóa vĩnh viễn, không thể khôi phục.`}
          confirmLabel="Xóa vĩnh viễn"
          busyLabel="Đang xóa…"
          busy={busy[confirm.doc.doc_id] === "del"}
          danger
          onConfirm={() => handlePermanent(confirm.doc)}
          onCancel={() => setConfirm(null)}
        />
      )}

      {items.length === 0 ? (
        <div className="trash-empty">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ opacity: 0.25 }}>
            <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/>
          </svg>
          <span>Thùng rác trống</span>
        </div>
      ) : (
        <div className="trash-info">
          Tài liệu trong thùng rác sẽ tự xóa sau <strong>30 ngày</strong>.
        </div>
      )}

      {items.map((doc) => {
        const ext = getExt(doc.file_name);
        const color = FORMAT_COLORS[ext] || "#888";
        const urgentSoon = doc.days_remaining <= 3;
        return (
          <div className="trash-item" key={doc.doc_id}>
            <span className="doc-item-badge" style={{ background: color }}>{ext.toUpperCase()}</span>
            <div className="trash-item-info">
              <span className="trash-item-name" title={doc.file_name}>{doc.file_name}</span>
              <span className={`trash-item-ttl${urgentSoon ? " urgent" : ""}`}>
                {doc.days_remaining === 0 ? "Xóa trong hôm nay" : `Còn ${doc.days_remaining} ngày`}
              </span>
            </div>
            <div className="doc-item-actions">
              <button className="btn-secondary btn-sm"
                disabled={!!busy[doc.doc_id]}
                onClick={() => handleRestore(doc)}>
                {busy[doc.doc_id] === "restore" ? "…" : "Khôi phục"}
              </button>
              <button className="btn-danger btn-sm"
                disabled={!!busy[doc.doc_id]}
                onClick={() => setConfirm({ doc })}>
                {busy[doc.doc_id] === "del" ? "…" : "Xóa vĩnh viễn"}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Main panel ─────────────────────────────────────────────────────────────

function DocumentPanel({ onIngested, onDeleted, onViewDoc }) {
  const [tab, setTab] = useState("docs");       // "docs" | "trash"
  const [mode, setMode] = useState("file");
  const [fileName, setFileName] = useState("demo.txt");
  const [text, setText] = useState("");
  const [files, setFiles] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [result, setResult] = useState(null);
  const [progress, setProgress] = useState(null);
  const [ingestStartTime, setIngestStartTime] = useState(0);
  const [error, setError] = useState("");
  const [parser, setParser] = useState("fast");
  const [fileInputKey, setFileInputKey] = useState(0);
  const [downloading, setDownloading] = useState({});
  const [confirm, setConfirm] = useState(null); // { type, doc }
  const [actionBusy, setActionBusy] = useState(false);

  const loadDocuments = async () => {
    try {
      setLoadingDocuments(true);
      const data = await getDocuments();
      setDocuments(data.documents || []);
    } catch {
      setDocuments([]);
    } finally {
      setLoadingDocuments(false);
    }
  };

  useEffect(() => {
    getDocuments()
      .then((data) => setDocuments(data.documents || []))
      .catch(() => setDocuments([]))
      .finally(() => setLoadingDocuments(false));
  }, []);

  const handleTextIngest = async () => {
    if (!fileName.trim() || !text.trim()) { setError("Vui lòng nhập tên tài liệu và nội dung."); return; }
    try {
      setLoading(true); setIngestStartTime(Date.now()); setResult(null); setError("");
      setProgress({ current: 1, total: 1, name: fileName });
      const data = await ingestText({ fileName, text });
      setResult(data); onIngested?.(data); await loadDocuments();
    } catch { setError("Không thể ingest tài liệu dạng text."); }
    finally { setLoading(false); setProgress(null); }
  };

  const handleFileUpload = async () => {
    if (files.length === 0) { setError("Vui lòng chọn ít nhất một file."); return; }
    setLoading(true); setIngestStartTime(Date.now()); setResult(null); setError("");
    const succeeded = [], failed = [];
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      setProgress({ current: i + 1, total: files.length, name: f.name });
      try {
        const data = await uploadDocument({ file: f, parser });
        succeeded.push(data); onIngested?.(data);
      } catch (err) {
        failed.push({ name: f.name, error: err?.response?.data?.detail || "Lỗi upload" });
      }
    }
    setFiles([]); setFileInputKey((k) => k + 1); setProgress(null); setLoading(false);
    await loadDocuments();
    const totalChunks = succeeded.reduce((s, r) => s + (r.chunk_count || 0), 0);
    setResult({ multi: true, succeeded: succeeded.length, total: files.length, totalChunks, failed });
  };

  const handleDelete = async (doc) => {
    setActionBusy(true);
    try {
      await deleteDocument({ docId: doc.doc_id });
      await loadDocuments();
      onDeleted?.();
    } catch { setError("Không thể xóa tài liệu."); }
    setActionBusy(false);
    setConfirm(null);
  };

  const handleDownload = async (doc) => {
    setDownloading((d) => ({ ...d, [doc.doc_id]: true }));
    try { await downloadFile(doc.doc_id, doc.file_name); }
    finally { setDownloading((d) => ({ ...d, [doc.doc_id]: false })); }
  };

  const handleResetAll = async () => {
    setActionBusy(true);
    try { setError(""); await resetAllDocuments(); await loadDocuments(); onDeleted?.(); }
    catch { setError("Không thể reset dữ liệu."); }
    setActionBusy(false);
    setConfirm(null);
  };

  return (
    <div className="panel">
      {confirm?.type === "delete" && (
        <ConfirmDialog
          title="Chuyển vào thùng rác"
          message={`"${confirm.doc.file_name}" sẽ được chuyển vào thùng rác. Bạn có thể khôi phục trong 30 ngày.`}
          confirmLabel="Chuyển vào thùng rác"
          busyLabel="Đang chuyển…"
          busy={actionBusy}
          danger
          onConfirm={() => handleDelete(confirm.doc)}
          onCancel={() => setConfirm(null)}
        />
      )}
      {confirm?.type === "reset" && (
        <ConfirmDialog
          title="Reset toàn bộ dữ liệu"
          message="Xóa vĩnh viễn tất cả tài liệu, vector store, knowledge graph và lịch sử chat. Không thể hoàn tác."
          confirmLabel="Xóa vĩnh viễn tất cả"
          busyLabel="Đang xóa toàn bộ…"
          busy={actionBusy}
          danger
          onConfirm={handleResetAll}
          onCancel={() => setConfirm(null)}
        />
      )}

      <div className="panel-header">
        <h2>Tài liệu</h2>
        <p>Upload hoặc dán nội dung để chatbot có dữ liệu truy xuất.</p>
      </div>

      <div className="tabs">
        <button type="button" className={mode === "file" ? "tab active" : "tab"}
          onClick={() => { setMode("file"); setResult(null); setError(""); }}>Upload file</button>
        <button type="button" className={mode === "text" ? "tab active" : "tab"}
          onClick={() => { setMode("text"); setResult(null); setError(""); }}>Dán text</button>
      </div>

      {mode === "file" && (
        <div className="form-group">
          <label>Chọn file (có thể chọn nhiều)</label>
          <input key={fileInputKey} type="file" accept=".txt,.md,.pdf,.docx,.json,.csv,.pptx" multiple
            onChange={(e) => { setFiles(Array.from(e.target.files || [])); setResult(null); setError(""); }} />
          <div className="form-group" style={{ marginTop: 10 }}>
            <label>Chế độ đọc</label>
            <select value={parser} onChange={(e) => setParser(e.target.value)}>
              <option value="fast">Nhanh — văn bản thường</option>
              <option value="pdfplumber">Bảng / layout — PDF có bảng</option>
              <option value="docling">PDF scan — OCR (chậm, ~1-2 phút mỗi 10 trang)</option>
            </select>
          </div>
          {files.length > 0 && (
            <div className="file-info" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
              {files.length === 1 ? (
                <div style={{ display: "flex", justifyContent: "space-between", width: "100%" }}>
                  <span>{files[0].name}</span><span>{(files[0].size / 1024).toFixed(1)} KB</span>
                </div>
              ) : (
                <>
                  <div style={{ display: "flex", justifyContent: "space-between", width: "100%" }}>
                    <strong>{files.length} files đã chọn</strong>
                    <span>{(files.reduce((s, f) => s + f.size, 0) / 1024).toFixed(1)} KB tổng</span>
                  </div>
                  {files.map((f, i) => (
                    <div key={i} style={{ display: "flex", justifyContent: "space-between", width: "100%", opacity: 0.7, fontSize: 12 }}>
                      <span>{f.name}</span><span>{(f.size / 1024).toFixed(1)} KB</span>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      )}

      {mode === "text" && (
        <>
          <div className="form-group">
            <label>Tên tài liệu</label>
            <input value={fileName} onChange={(e) => setFileName(e.target.value)} placeholder="VD: quy_dinh_benh_vien.txt" />
          </div>
          <div className="form-group">
            <label>Nội dung</label>
            <textarea value={text} onChange={(e) => setText(e.target.value)}
              placeholder="Dán nội dung tài liệu vào đây..." rows={10} />
          </div>
        </>
      )}

      <button className="btn-primary" onClick={mode === "file" ? handleFileUpload : handleTextIngest} disabled={loading}>
        {loading ? "Đang xử lý..." : "Ingest tài liệu"}
      </button>

      {loading && <IngestProgress progress={progress} startTime={ingestStartTime} parser={parser} />}
      {error && <div className="error">{error}</div>}

      {result && result.multi && (
        <div className="success">
          <strong>Hoàn tất {result.succeeded}/{result.total} tài liệu · {result.totalChunks} chunks</strong>
          {result.failed.map((f) => (
            <span key={f.name} style={{ color: "var(--error-text)" }}>{f.name}: {f.error}</span>
          ))}
        </div>
      )}
      {result && !result.multi && (
        <div className="success">
          <strong>Ingest thành công — {result.chunk_count} chunks</strong>
          <span>{result.file_name}</span>
          {result.metrics && (
            <span style={{ opacity: 0.7, fontSize: 12 }}>
              {result.metrics.parse_time_sec != null && `Đọc ${result.metrics.parse_time_sec}s · `}
              {result.metrics.embedding_time_sec != null && `Embed ${result.metrics.embedding_time_sec}s · `}
              {result.metrics.total_time_sec != null && `Tổng ${result.metrics.total_time_sec}s`}
            </span>
          )}
        </div>
      )}

      {/* ── Document list tabs ── */}
      <div className="document-list">
        <div className="document-list-header">
          <div className="doc-list-tabs">
            <button type="button"
              className={`doc-list-tab${tab === "docs" ? " active" : ""}`}
              onClick={() => setTab("docs")}>
              Đã ingest ({documents.length})
            </button>
            <button type="button"
              className={`doc-list-tab${tab === "trash" ? " active" : ""}`}
              onClick={() => setTab("trash")}>
              🗑 Thùng rác
            </button>
          </div>
          {tab === "docs" && (
            <div style={{ display: "flex", gap: 6 }}>
              <button type="button" className="btn-secondary" onClick={loadDocuments}>Làm mới</button>
              <button type="button" className="btn-danger" onClick={() => setConfirm({ type: "reset" })}>
                Reset tất cả
              </button>
            </div>
          )}
        </div>

        {tab === "docs" && (
          <>
            {loadingDocuments && <div className="small-muted">Đang tải...</div>}
            {!loadingDocuments && documents.length === 0 && <div className="small-muted">Chưa có tài liệu nào.</div>}
            {documents.map((doc) => {
              const ext = getExt(doc.file_name);
              const color = FORMAT_COLORS[ext] || "#888";
              return (
                <div className="document-item" key={doc.doc_id}>
                  <span className="doc-item-badge" style={{ background: color }}>{ext.toUpperCase()}</span>
                  <div className="document-item-info">
                    <button type="button" className="doc-item-name-btn"
                      onClick={() => onViewDoc?.(doc)} title="Nhấn để xem tài liệu">
                      {doc.file_name}
                    </button>
                    <span>{doc.chunk_count} chunks · <small style={{ opacity: 0.5 }}>{doc.doc_id.slice(0, 8)}</small></span>
                  </div>
                  <div className="doc-item-actions">
                    <button type="button" className="btn-icon" title="Tải về"
                      disabled={downloading[doc.doc_id]}
                      onClick={() => handleDownload(doc)}>
                      {downloading[doc.doc_id] ? "…" : (
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                          <polyline points="7 10 12 15 17 10"/>
                          <line x1="12" y1="15" x2="12" y2="3"/>
                        </svg>
                      )}
                    </button>
                    <button type="button" className="btn-danger btn-sm"
                      onClick={() => setConfirm({ type: "delete", doc })}>
                      Xóa
                    </button>
                  </div>
                </div>
              );
            })}
          </>
        )}

        {tab === "trash" && <TrashPanel onRestored={loadDocuments} />}
      </div>
    </div>
  );
}

export default DocumentPanel;
