import { useEffect, useRef, useState } from "react";
import { getDocuments, getDocumentChunks, getDocumentFileUrl, getDocumentPreviewUrl } from "../api/client";

const BASE_URL = "http://localhost:8000";

// ── Helpers ────────────────────────────────────────────────────────────────

function getExt(doc) {
  return (doc.file_name || "").toLowerCase().split(".").pop();
}

function parseCSV(text) {
  const rows = [];
  let row = [], cell = "", inQ = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (inQ && text[i + 1] === '"') { cell += '"'; i++; }
      else inQ = !inQ;
    } else if (c === ',' && !inQ) {
      row.push(cell); cell = "";
    } else if ((c === '\n' || c === '\r') && !inQ) {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else {
      cell += c;
    }
  }
  if (row.length || cell) { row.push(cell); rows.push(row); }
  return rows.filter(r => r.some(c => c.trim()));
}

async function downloadFile(docId, fileName) {
  const res = await fetch(`${BASE_URL}/api/documents/${docId}/file`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = fileName; a.click();
  URL.revokeObjectURL(url);
}

// ── Sidebar ────────────────────────────────────────────────────────────────

const FORMAT_COLORS = {
  pdf: "#e45",  json: "#f90", csv: "#0b9",
  docx: "#48f", pptx: "#f60", txt: "#8af", md: "#a8f",
};

function DocList({ docs, selectedId, onSelect }) {
  return (
    <aside className="docview-sidebar">
      <h3>Tài liệu</h3>
      {docs.length === 0 && <p className="docview-empty">Chưa có tài liệu nào.</p>}
      <ul className="docview-list">
        {docs.map((d) => {
          const ext = getExt(d);
          const color = FORMAT_COLORS[ext] || "#888";
          return (
            <li
              key={d.doc_id}
              className={`docview-item${d.doc_id === selectedId ? " active" : ""}`}
              onClick={() => onSelect(d)}
            >
              <span className="docview-item-badge" style={{ background: color }}>
                {ext.toUpperCase()}
              </span>
              <span className="docview-item-info">
                <span className="docview-name" title={d.file_name}>{d.file_name}</span>
                <span className="docview-meta">
                  {d.chunk_count} chunks
                  {d.uploaded_at && <> · {new Date(d.uploaded_at).toLocaleDateString("vi-VN")}</>}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}

// ── Resizable table ────────────────────────────────────────────────────────

function ResizableTable({ headers, rows }) {
  const [widths, setWidths] = useState(() => headers.map(() => 150));
  const dragging = useRef(null);

  const onMouseDown = (i, e) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = widths[i];
    dragging.current = { i, startX, startW };

    const onMove = (ev) => {
      const { i: idx, startX: sx, startW: sw } = dragging.current;
      setWidths((prev) => {
        const next = [...prev];
        next[idx] = Math.max(60, sw + ev.clientX - sx);
        return next;
      });
    };
    const onUp = () => {
      dragging.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  return (
    <div className="docview-table-wrap">
      <table className="docview-table">
        <colgroup>
          {widths.map((w, i) => <col key={i} style={{ width: w }} />)}
        </colgroup>
        <thead>
          <tr>
            {headers.map((h, i) => (
              <th key={i}>
                <span className="docview-th-text" title={h}>{h}</span>
                <span className="docview-col-resize" onMouseDown={(e) => onMouseDown(i, e)} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {headers.map((_, j) => {
                const val = String(row[j] ?? "");
                return <td key={j} title={val}>{val}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Icons ──────────────────────────────────────────────────────────────────

const IconDownload = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="7 10 12 15 17 10"/>
    <line x1="12" y1="15" x2="12" y2="3"/>
  </svg>
);

const IconExpand = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M8 3H5a2 2 0 0 0-2 2v3"/>
    <path d="M21 8V5a2 2 0 0 0-2-2h-3"/>
    <path d="M3 16v3a2 2 0 0 0 2 2h3"/>
    <path d="M16 21h3a2 2 0 0 0 2-2v-3"/>
  </svg>
);

const IconCollapse = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M8 3v3a2 2 0 0 1-2 2H3"/>
    <path d="M21 8h-3a2 2 0 0 1-2-2V3"/>
    <path d="M3 16h3a2 2 0 0 1 2 2v3"/>
    <path d="M16 21v-3a2 2 0 0 1 2-2h3"/>
  </svg>
);

const IconBack = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="15 18 9 12 15 6"/>
  </svg>
);

// ── Download button ──────────────────────────────────────────────────────────

function DownloadBar({ doc }) {
  const [busy, setBusy] = useState(false);
  const handle = async () => {
    setBusy(true);
    try { await downloadFile(doc.doc_id, doc.file_name); }
    finally { setBusy(false); }
  };
  return (
    <button type="button" className="btn-icon" title={`Tải về ${doc.file_name}`} onClick={handle} disabled={busy}>
      {busy ? "…" : <IconDownload />}
    </button>
  );
}

// ── Viewers ────────────────────────────────────────────────────────────────

function PdfViewer({ doc }) {
  return <iframe src={getDocumentFileUrl(doc.doc_id)} title={doc.file_name} className="docview-pdf" />;
}

function TextViewer({ doc }) {
  const [content, setContent] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch(`${BASE_URL}/api/documents/${doc.doc_id}/file`)
      .then((r) => r.text()).then(setContent)
      .catch(() => setError("Không tải được nội dung."));
  }, [doc.doc_id]);
  if (error) return <div className="error">{error}</div>;
  if (!content) return <div className="docview-loading">Đang tải…</div>;
  return <pre className="docview-text">{content}</pre>;
}

function JsonViewer({ doc }) {
  const [content, setContent] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch(`${BASE_URL}/api/documents/${doc.doc_id}/file`)
      .then((r) => r.text())
      .then((text) => {
        try { setContent(JSON.stringify(JSON.parse(text), null, 2)); }
        catch { setContent(text); }
      })
      .catch(() => setError("Không tải được nội dung."));
  }, [doc.doc_id]);
  if (error) return <div className="error">{error}</div>;
  if (!content) return <div className="docview-loading">Đang tải…</div>;
  return <pre className="docview-text">{content}</pre>;
}

function CsvViewer({ doc }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch(`${BASE_URL}/api/documents/${doc.doc_id}/file`)
      .then((r) => r.text())
      .then((text) => {
        const rows = parseCSV(text);
        const [headers, ...body] = rows;
        setData({ headers, rows: body });
      })
      .catch(() => setError("Không tải được nội dung."));
  }, [doc.doc_id]);
  if (error) return <div className="error">{error}</div>;
  if (!data) return <div className="docview-loading">Đang tải…</div>;
  return <ResizableTable headers={data.headers} rows={data.rows} />;
}

function DocxViewer({ doc }) {
  const [html, setHtml] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch(`${BASE_URL}/api/documents/${doc.doc_id}/file`)
      .then((r) => r.arrayBuffer())
      .then(async (buf) => {
        const mammoth = await import("mammoth");
        const result = await mammoth.convertToHtml({ arrayBuffer: buf });
        setHtml(result.value);
      })
      .catch(() => setError("Không render được file Word."));
  }, [doc.doc_id]);
  if (error) return <div className="error">{error}</div>;
  if (!html) return <div className="docview-loading">Đang tải…</div>;
  return <div className="docview-docx" dangerouslySetInnerHTML={{ __html: html }} />;
}

function PptxViewer({ doc }) {
  const [status, setStatus] = useState("checking"); // "checking" | "ok" | "failed"
  const previewUrl = getDocumentPreviewUrl(doc.doc_id);

  useEffect(() => {
    fetch(previewUrl, { method: "HEAD" })
      .then((r) => setStatus(r.ok ? "ok" : "failed"))
      .catch(() => setStatus("failed"));
  }, [previewUrl]);

  if (status === "checking") return <div className="docview-loading">Đang kiểm tra bản xem trước…</div>;

  if (status === "failed") {
    return (
      <div className="docview-pptx-wrap">
        <div className="docview-pptx-msg">
          Chưa có bản xem trước PDF — cần khởi động Gotenberg (<code>docker compose up -d gotenberg</code>) rồi upload lại file.
        </div>
      </div>
    );
  }

  return <iframe src={previewUrl} title={doc.file_name} className="docview-pdf" />;
}

function ChunkViewer({ doc }) {
  const [chunks, setChunks] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getDocumentChunks(doc.doc_id)
      .then((data) => setChunks(data.chunks))
      .catch(() => setError("Không tải được nội dung."));
  }, [doc.doc_id]);
  if (error) return <div className="error">{error}</div>;
  if (!chunks) return <div className="docview-loading">Đang tải…</div>;
  return (
    <div className="docview-chunks">
      {chunks.map((c, i) => (
        <div key={c.chunk_id} className="docview-chunk">
          <div className="docview-chunk-label">Chunk {i + 1}</div>
          <pre className="docview-chunk-text">{c.text}</pre>
        </div>
      ))}
    </div>
  );
}

function pickViewer(doc) {
  const k = doc.doc_id;
  switch (getExt(doc)) {
    case "pdf":  return <PdfViewer  key={k} doc={doc} />;
    case "txt":
    case "md":   return <TextViewer key={k} doc={doc} />;
    case "json": return <JsonViewer key={k} doc={doc} />;
    case "csv":  return <CsvViewer  key={k} doc={doc} />;
    case "docx": return <DocxViewer key={k} doc={doc} />;
    case "pptx": return <PptxViewer key={k} doc={doc} />;
    default:     return <ChunkViewer key={k} doc={doc} />;
  }
}

// ── Layout ─────────────────────────────────────────────────────────────────

function DocContent({ doc, fullscreen, onToggleFullscreen, onBack }) {
  const ext = getExt(doc);
  const label = { pdf:"PDF", json:"JSON", csv:"CSV", txt:"TXT", md:"Markdown",
                  docx:"Word", pptx:"PowerPoint" }[ext] || ext.toUpperCase();
  const color = FORMAT_COLORS[ext] || "#888";

  return (
    <div className="docview-content">
      <div className="docview-content-header">
        {!fullscreen && (
          <button type="button" className="btn-icon docview-back-btn" title="Quay lại danh sách" onClick={onBack}>
            <IconBack />
          </button>
        )}
        <span className="docview-format-badge" style={{ background: color }}>{label}</span>
        <h3 title={doc.file_name}>{doc.file_name}</h3>
        <div className="docview-content-meta">
          <span>{doc.chunk_count} chunks</span>
          {doc.uploaded_at && (
            <span>Upload: {new Date(doc.uploaded_at).toLocaleString("vi-VN")}</span>
          )}
        </div>
        <div className="docview-content-actions">
          <DownloadBar doc={doc} />
          <button
            type="button"
            className="btn-icon"
            title={fullscreen ? "Thu nhỏ" : "Mở rộng toàn màn hình"}
            onClick={onToggleFullscreen}
          >
            {fullscreen ? <IconCollapse /> : <IconExpand />}
          </button>
        </div>
      </div>
      {pickViewer(doc)}
    </div>
  );
}

function DocumentViewer({ initialDoc = null }) {
  const [docs, setDocs] = useState([]);
  const [selectedDoc, setSelectedDoc] = useState(initialDoc);
  const [loading, setLoading] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    getDocuments()
      .then((data) => {
        const list = data.documents || [];
        setDocs(list);
        // If initialDoc passed but missing some fields, replace with full record
        if (initialDoc) {
          const full = list.find((d) => d.doc_id === initialDoc.doc_id);
          if (full) setSelectedDoc(full);
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className={`panel docview-panel${fullscreen ? " docview-fullscreen" : ""}`}>
      {!fullscreen && (
        <div className="panel-header">
          <div>
            <h2>Xem tài liệu</h2>
            <p>Xem nội dung các tài liệu đã ingest.</p>
          </div>
        </div>
      )}
      {loading ? (
        <div className="docview-loading">Đang tải…</div>
      ) : (
        <div className={`docview-body${selectedDoc ? " has-selection" : ""}`}>
          {!fullscreen && (
            <DocList docs={docs} selectedId={selectedDoc?.doc_id} onSelect={setSelectedDoc} />
          )}
          <div className="docview-main">
            {selectedDoc
              ? (
                <DocContent
                  doc={selectedDoc}
                  fullscreen={fullscreen}
                  onToggleFullscreen={() => setFullscreen((f) => !f)}
                  onBack={() => setSelectedDoc(null)}
                />
              )
              : <div className="docview-placeholder">Chọn một tài liệu để xem nội dung.</div>
            }
          </div>
        </div>
      )}
    </div>
  );
}

export default DocumentViewer;
