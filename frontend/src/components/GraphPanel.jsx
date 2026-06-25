import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import ForceGraph from "force-graph";
import {
  getGraphStatus,
  getGraphVisualize,
  triggerGraphExtraction,
  reconnectNeo4j,
  getVectorSimilarity,
  getDocuments,
  getDocumentChunks,
} from "../api/client";

const ENTITY_COLORS = {
  Thuốc: "#3b82f6",
  Bệnh: "#ef4444",
  Triệu_chứng: "#f97316",
  Xét_nghiệm: "#8b5cf6",
  Thủ_thuật: "#06b6d4",
  Cơ_quan: "#22c55e",
  Tình_trạng: "#eab308",
  Nhóm_thuốc: "#93c5fd",
  Hoạt_chất: "#f472b6",
  Tác_dụng_phụ: "#dc2626",
  Chỉ_số: "#9ca3af",
  Vi_khuẩn: "#b45309",
  Virus: "#a855f7",
};
const DEFAULT_COLOR = "#64748b";

const FORMAT_COLORS = {
  pdf:"#e45", json:"#f90", csv:"#0b9",
  docx:"#48f", pptx:"#f60", txt:"#8af", md:"#a8f",
};

function getExt(name) { return (name || "").toLowerCase().split(".").pop(); }

const DOC_COLORS = [
  "#3b82f6", "#ef4444", "#22c55e", "#f59e0b", "#8b5cf6",
  "#06b6d4", "#f97316", "#ec4899", "#14b8a6", "#6366f1",
  "#84cc16", "#a78bfa",
];

// ── Searchable select combobox ────────────────────────────────────────────────

function SearchableSelect({ options, value, onChange, placeholder }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const wrapRef = useRef(null);
  const inputRef = useRef(null);

  const selected = options.find((o) => o.value === value);
  const filtered = query
    ? options.filter((o) =>
        o.label.toLowerCase().includes(query.toLowerCase())
      )
    : options;

  useEffect(() => {
    const handler = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
        setQuery("");
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const openDropdown = () => {
    setOpen(true);
    setTimeout(() => inputRef.current?.focus(), 0);
  };

  const handleSelect = (opt) => {
    onChange(opt.value);
    setQuery("");
    setOpen(false);
  };

  const handleClear = (e) => {
    e.stopPropagation();
    onChange("");
    setQuery("");
    setOpen(false);
  };

  return (
    <div className="ss-wrap" ref={wrapRef}>
      <div
        className={`ss-control${open ? " ss-open" : ""}`}
        onClick={openDropdown}
      >
        {open ? (
          <input
            ref={inputRef}
            className="ss-input"
            type="text"
            placeholder="Tìm tài liệu…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onClick={(e) => e.stopPropagation()}
          />
        ) : (
          <span className={`ss-label${!selected ? " ss-placeholder" : ""}`}>
            {selected ? selected.label : placeholder}
          </span>
        )}
        <span className="ss-caret">{open ? "▴" : "▾"}</span>
      </div>

      {open && (
        <div className="ss-dropdown">
          {value && (
            <div className="ss-option ss-clear" onClick={handleClear}>
              ✕ Bỏ chọn
            </div>
          )}
          {filtered.length === 0 && (
            <div className="ss-no-results">Không tìm thấy</div>
          )}
          {filtered.map((o) => (
            <div
              key={o.value}
              className={`ss-option${o.value === value ? " ss-selected" : ""}`}
              onClick={() => handleSelect(o)}
            >
              {o.label}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Force-graph canvas ────────────────────────────────────────────────────────

function GraphCanvas({ data, selectedId, onNodeClick }) {
  const containerRef = useRef(null);
  const fgRef = useRef(null);
  const selectedIdRef = useRef(selectedId);
  const onClickRef = useRef(onNodeClick);

  useEffect(() => { selectedIdRef.current = selectedId; }, [selectedId]);
  useEffect(() => { onClickRef.current = onNodeClick; }, [onNodeClick]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    el.innerHTML = "";
    if (!data.nodes.length) return;

    // Measure after layout is flushed
    const w = el.clientWidth || el.offsetWidth || 600;
    const h = el.clientHeight || el.offsetHeight || 420;

    const fg = ForceGraph()(el)
      .backgroundColor("#f8f9fa")
      .width(w)
      .height(h)
      .graphData(data)
      .nodeLabel((n) =>
        `${n.name}${n.type ? ` · ${n.type.replace(/_/g, " ")}` : ""}`
      )
      .nodeCanvasObject((node, ctx, gs) => {
        const r = 6;
        const isSelected = node.id === selectedIdRef.current;
        const color = ENTITY_COLORS[node.type] || DEFAULT_COLOR;

        if (isSelected) {
          ctx.beginPath();
          ctx.arc(node.x, node.y, r + 4, 0, 2 * Math.PI);
          ctx.fillStyle = color + "40";
          ctx.fill();
        }

        ctx.beginPath();
        ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
        ctx.fillStyle = color;
        ctx.fill();

        if (isSelected) {
          ctx.strokeStyle = "#fff";
          ctx.lineWidth = 1.5 / gs;
          ctx.stroke();
        }

        if (gs > 0.75) {
          const fs = Math.min(11, 10 / gs);
          ctx.font = `${fs}px Inter, sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "top";
          ctx.fillStyle = "#374151";
          const lbl =
            node.name.length > 20
              ? node.name.slice(0, 18) + "…"
              : node.name;
          ctx.fillText(lbl, node.x, node.y + r + 2 / gs);
        }
      })
      .nodeCanvasObjectMode(() => "replace")
      .linkColor(() => "rgba(148,163,184,0.5)")
      .linkWidth(1)
      .linkDirectionalArrowLength(4)
      .linkDirectionalArrowRelPos(0.85)
      .linkCanvasObjectMode(() => "after")
      .linkCanvasObject((link, ctx, gs) => {
        if (gs < 1.3) return;
        const s = link.source;
        const t = link.target;
        if (typeof s !== "object" || !s.x) return;
        const mx = (s.x + t.x) / 2;
        const my = (s.y + t.y) / 2;
        const lbl = link.label || "";
        if (!lbl) return;
        const fs = 8 / gs;
        ctx.font = `${fs}px Inter, sans-serif`;
        const tw = ctx.measureText(lbl).width;
        const p = 2 / gs;
        ctx.fillStyle = "rgba(255,255,255,0.9)";
        ctx.fillRect(mx - tw / 2 - p, my - fs / 2 - p, tw + p * 2, fs + p * 2);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#64748b";
        ctx.fillText(lbl, mx, my);
      })
      .onNodeClick((node) => onClickRef.current?.(node));

    fgRef.current = fg;

    const fitTimer = setTimeout(() => {
      fgRef.current?.zoomToFit(400, 40);
    }, 800);

    const obs = new ResizeObserver((entries) => {
      const rect = entries[0].contentRect;
      if (rect.width > 0) fgRef.current?.width(rect.width);
      if (rect.height > 0) fgRef.current?.height(rect.height);
    });
    obs.observe(el);

    return () => {
      clearTimeout(fitTimer);
      obs.disconnect();
      el.innerHTML = "";
      fgRef.current = null;
    };
  }, [data]);

  // Fill the parent entirely — parent (.graph-canvas-wrap) controls the height
  return <div ref={containerRef} style={{ width: "100%", height: "100%" }} />;
}

// ── Status pane ───────────────────────────────────────────────────────────────

function StatusBadge({ status }) {
  const map = {
    running: { label: "Đang xử lý", cls: "badge-running" },
    done:    { label: "Hoàn thành",  cls: "badge-done" },
    failed:  { label: "Lỗi",         cls: "badge-failed" },
    skipped: { label: "Bỏ qua",      cls: "badge-skipped" },
  };
  const { label, cls } = map[status] || { label: status, cls: "" };
  return <span className={`status-badge ${cls}`}>{label}</span>;
}

function StatusPane({ jobs, onTrigger, onViewDoc }) {
  if (!jobs.length) {
    return (
      <p className="empty-hint">
        Chưa có tài liệu nào được xử lý graph.<br />
        Upload tài liệu để bắt đầu trích xuất tự động.
      </p>
    );
  }
  return (
    <div className="status-list">
      {jobs.map((job) => {
        const pct =
          job.total_chunks > 0
            ? Math.round((job.processed_chunks / job.total_chunks) * 100)
            : 0;
        const ext = getExt(job.file_name);
        const color = FORMAT_COLORS[ext] || "#888";
        return (
          <div key={job.doc_id} className="status-card">
            <div className="status-card-header">
              <span className="doc-item-badge" style={{ background: color }}>
                {ext.toUpperCase()}
              </span>
              <button
                type="button"
                className="status-file-name doc-item-name-btn"
                title="Nhấn để xem tài liệu"
                onClick={() => onViewDoc?.({ doc_id: job.doc_id, file_name: job.file_name })}
              >
                {job.file_name}
              </button>
              <StatusBadge status={job.status} />
            </div>

            {job.status === "running" && (
              <>
                <div className="progress-bar-wrapper">
                  <div
                    className="progress-bar-fill"
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="progress-label">
                  {job.processed_chunks} / {job.total_chunks} chunks ({pct}%)
                </span>
              </>
            )}

            <div className="status-card-stats">
              <span>{job.entities_extracted} thực thể</span>
              <span>·</span>
              <span>{job.relations_extracted} quan hệ</span>
              {job.status === "running" && job.entities_extracted > 0 && (
                <span className="stats-note">(đang cập nhật…)</span>
              )}
              {job.finished_at && (
                <>
                  <span>·</span>
                  <span className="status-time">
                    {new Date(job.finished_at).toLocaleString("vi-VN")}
                  </span>
                </>
              )}
            </div>

            {job.error && <p className="status-error">{job.error}</p>}

            {(job.status === "failed" || job.status === "skipped") && (
              <button
                type="button"
                className="btn-secondary"
                style={{ fontSize: 11, padding: "4px 10px", alignSelf: "flex-start" }}
                onClick={() => onTrigger(job.doc_id)}
              >
                Thử lại
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ── Graph visualization pane ──────────────────────────────────────────────────

function GraphPane({ graphData, loading, selectedNode, onNodeClick, mode, onModeChange, totalEntities, totalRelations }) {
  const usedTypes = [
    ...new Set(graphData.nodes.map((n) => n.type).filter(Boolean)),
  ];

  const nodeRelations = selectedNode
    ? graphData.links
        .filter((l) => {
          const srcId = typeof l.source === "object" ? l.source.id : l.source;
          const tgtId = typeof l.target === "object" ? l.target.id : l.target;
          return srcId === selectedNode.id || tgtId === selectedNode.id;
        })
        .slice(0, 12)
    : [];

  return (
    <div className="graph-pane">
      <div className="graph-controls">
        <div className="graph-mode-toggle">
          <button
            type="button"
            className={`graph-mode-btn${mode === "connected" ? " active" : ""}`}
            onClick={() => onModeChange("connected")}
          >
            Có quan hệ
          </button>
          <button
            type="button"
            className={`graph-mode-btn${mode === "all" ? " active" : ""}`}
            onClick={() => onModeChange("all")}
          >
            Tất cả
          </button>
        </div>
        {totalEntities > 0 && (
          <span className="graph-stats">
            {totalEntities} thực thể · {totalRelations} quan hệ
            {graphData.nodes.length > 0 && graphData.nodes.length !== totalEntities && (
              <span className="graph-stats-unique">
                ({graphData.nodes.length} duy nhất)
              </span>
            )}
          </span>
        )}
      </div>

      {usedTypes.length > 0 && (
        <div className="legend">
          {usedTypes.map((type) => (
            <div key={type} className="legend-item">
              <span
                className="legend-dot"
                style={{ background: ENTITY_COLORS[type] || DEFAULT_COLOR }}
              />
              <span className="legend-label">{type.replace(/_/g, " ")}</span>
            </div>
          ))}
        </div>
      )}

      <div className="graph-viewport">
        <div className="graph-canvas-wrap">
          {loading && <div className="graph-overlay">Đang tải đồ thị…</div>}
          {!loading && graphData.nodes.length === 0 && (
            <div className="graph-overlay">
              Chưa có dữ liệu graph.<br />
              Ingest tài liệu và chờ trích xuất hoàn tất.
            </div>
          )}
          {!loading && graphData.nodes.length > 0 && (
            <GraphCanvas
              data={graphData}
              selectedId={selectedNode?.id ?? null}
              onNodeClick={onNodeClick}
            />
          )}
        </div>

        {selectedNode && (
          <div className="node-detail">
            <div className="node-detail-header">
              <span
                className="node-type-dot"
                style={{
                  background:
                    ENTITY_COLORS[selectedNode.type] || DEFAULT_COLOR,
                }}
              />
              <span className="node-detail-name">{selectedNode.name}</span>
            </div>

            {selectedNode.type && (
              <div className="node-detail-type">
                {selectedNode.type.replace(/_/g, " ")}
              </div>
            )}

            {selectedNode.aliases?.length > 0 && (
              <div>
                <span className="node-aliases-label">Tên khác</span>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                  {selectedNode.aliases.map((a) => (
                    <span key={a} className="alias-tag">
                      {a}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {nodeRelations.length > 0 && (
              <div>
                <span className="node-aliases-label">Quan hệ</span>
                <div className="node-relations-list">
                  {nodeRelations.map((l, i) => {
                    const srcId = typeof l.source === "object" ? l.source.id : l.source;
                    const isOutgoing = srcId === selectedNode.id;
                    const other = isOutgoing
                      ? (typeof l.target === "object" ? l.target.name : l.target)
                      : (typeof l.source === "object" ? l.source.name : l.source);
                    return (
                      <div key={i} className="node-relation-item">
                        <span className={`rel-arrow${isOutgoing ? "" : " rel-arrow-in"}`}>
                          {isOutgoing ? "→" : "←"}
                        </span>
                        <span className="rel-type">{l.label}</span>
                        <span className="rel-target">{other}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <button
              type="button"
              className="btn-secondary"
              style={{ fontSize: 11, padding: "4px 10px", marginTop: "auto" }}
              onClick={() => onNodeClick(null)}
            >
              Đóng
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Vector-space force graph canvas ──────────────────────────────────────────

function VectorGraphCanvas({ data, docColors, selectedId, onNodeClick }) {
  const containerRef = useRef(null);
  const fgRef = useRef(null);
  const selectedIdRef = useRef(selectedId);
  const onClickRef = useRef(onNodeClick);

  useEffect(() => { selectedIdRef.current = selectedId; }, [selectedId]);
  useEffect(() => { onClickRef.current = onNodeClick; }, [onNodeClick]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    el.innerHTML = "";
    if (!data.nodes.length) return;

    const w = el.clientWidth || el.offsetWidth || 600;
    const h = el.clientHeight || el.offsetHeight || 420;

    const fg = ForceGraph()(el)
      .backgroundColor("#f8f9fa")
      .width(w)
      .height(h)
      .graphData(data)
      .nodeLabel((n) =>
        `${n.file_name} · chunk ${n.chunk_id}\n${n.text.slice(0, 120)}…`
      )
      .nodeCanvasObject((node, ctx, gs) => {
        const r = 5;
        const color = docColors[node.doc_id] || DEFAULT_COLOR;
        const isSelected = node.id === selectedIdRef.current;
        if (isSelected) {
          ctx.beginPath();
          ctx.arc(node.x, node.y, r + 4, 0, 2 * Math.PI);
          ctx.fillStyle = color + "40";
          ctx.fill();
        }
        ctx.beginPath();
        ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
        ctx.fillStyle = color;
        ctx.fill();
        if (isSelected) {
          ctx.strokeStyle = "#fff";
          ctx.lineWidth = 1.5 / gs;
          ctx.stroke();
        }
        if (gs > 1.5) {
          const fs = Math.min(9, 8 / gs);
          ctx.font = `${fs}px Inter, sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "top";
          ctx.fillStyle = "#374151";
          ctx.fillText(`c${node.chunk_id}`, node.x, node.y + r + 2 / gs);
        }
      })
      .nodeCanvasObjectMode(() => "replace")
      .linkColor((l) => {
        const opacity = 0.15 + l.similarity * 0.6;
        return `rgba(99,102,241,${opacity.toFixed(2)})`;
      })
      .linkWidth((l) => Math.max(0.4, l.similarity * 2.5))
      .linkDirectionalArrowLength(0)
      .onNodeClick((node) => onClickRef.current?.(node));

    fgRef.current = fg;
    const fitTimer = setTimeout(() => fgRef.current?.zoomToFit(400, 40), 800);
    const obs = new ResizeObserver((entries) => {
      const rect = entries[0].contentRect;
      if (rect.width > 0) fgRef.current?.width(rect.width);
      if (rect.height > 0) fgRef.current?.height(rect.height);
    });
    obs.observe(el);
    return () => {
      clearTimeout(fitTimer);
      obs.disconnect();
      el.innerHTML = "";
      fgRef.current = null;
    };
  }, [data, docColors]);

  return <div ref={containerRef} style={{ width: "100%", height: "100%" }} />;
}

// ── Vector graph pane (sub-tab 1) ─────────────────────────────────────────────

function VectorGraphPane({ docs, active }) {
  const [data, setData] = useState({ nodes: [], links: [] });
  const [loading, setLoading] = useState(false);
  const [docId, setDocId] = useState("");
  const [threshold, setThreshold] = useState(0.70);
  const [selectedNode, setSelectedNode] = useState(null);
  const [loadTrigger, setLoadTrigger] = useState(0);

  const docColors = useMemo(() => {
    const map = {};
    docs.forEach((d, i) => { map[d.doc_id] = DOC_COLORS[i % DOC_COLORS.length]; });
    return map;
  }, [docs]);

  // Auto-load when tab becomes active
  useEffect(() => {
    if (active) setLoadTrigger((t) => t + 1);
  }, [active]);

  useEffect(() => {
    if (!loadTrigger) return;
    setLoading(true);
    setSelectedNode(null);
    getVectorSimilarity({ docId: docId || null, threshold })
      .then((d) => setData(d))
      .catch(() => setData({ nodes: [], links: [] }))
      .finally(() => setLoading(false));
  }, [loadTrigger]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleApply = useCallback(() => setLoadTrigger((t) => t + 1), []);

  return (
    <div className="vg-pane">
      <div className="graph-controls">
        <SearchableSelect
          options={docs.map((d) => ({ value: d.doc_id, label: d.file_name }))}
          value={docId}
          onChange={setDocId}
          placeholder="Tất cả tài liệu"
        />

        <label className="vg-slider-label">
          Ngưỡng:&nbsp;<strong>{threshold.toFixed(2)}</strong>
          <input
            type="range" min={0.5} max={0.99} step={0.01}
            value={threshold}
            onChange={(e) => setThreshold(parseFloat(e.target.value))}
            className="vg-slider"
          />
        </label>

        <button type="button" className="btn-secondary" onClick={handleApply} disabled={loading}>
          {loading ? "Đang tải…" : "Cập nhật"}
        </button>

        {data.nodes.length > 0 && (
          <span className="graph-stats">
            {data.nodes.length} chunks · {data.links.length} cạnh
          </span>
        )}
      </div>

      {docs.length > 0 && (
        <div className="legend">
          {docs.map((d, i) => (
            <div key={d.doc_id} className="legend-item">
              <span className="legend-dot" style={{ background: DOC_COLORS[i % DOC_COLORS.length] }} />
              <span className="legend-label" title={d.file_name}>
                {d.file_name.length > 32 ? d.file_name.slice(0, 30) + "…" : d.file_name}
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="graph-viewport">
        <div className="graph-canvas-wrap">
          {loading && <div className="graph-overlay">Đang tính độ tương đồng…</div>}
          {!loading && data.nodes.length === 0 && (
            <div className="graph-overlay">
              Chưa có dữ liệu.<br />Ingest tài liệu và nhấn Cập nhật.
            </div>
          )}
          {!loading && data.nodes.length > 0 && (
            <VectorGraphCanvas
              data={data}
              docColors={docColors}
              selectedId={selectedNode?.id ?? null}
              onNodeClick={(n) => setSelectedNode(n || null)}
            />
          )}
        </div>

        {selectedNode && (
          <div className="node-detail">
            <div className="node-detail-header">
              <span
                className="node-type-dot"
                style={{ background: docColors[selectedNode.doc_id] || DEFAULT_COLOR }}
              />
              <span className="node-detail-name">
                {selectedNode.file_name} · chunk {selectedNode.chunk_id}
              </span>
            </div>
            <div className="vg-chunk-preview">{selectedNode.text}</div>
            <button
              type="button" className="btn-secondary"
              style={{ fontSize: 11, padding: "4px 10px", marginTop: "auto" }}
              onClick={() => setSelectedNode(null)}
            >
              Đóng
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Chunk visualization pane (sub-tab 2) ──────────────────────────────────────

function ChunkVizPane({ docs, active }) {
  const [selectedDocId, setSelectedDocId] = useState("");
  const [chunks, setChunks] = useState([]);
  const [loading, setLoading] = useState(false);
  const [expandedIdx, setExpandedIdx] = useState(null);

  useEffect(() => {
    if (docs.length > 0 && !selectedDocId) setSelectedDocId(docs[0].doc_id);
  }, [docs]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!selectedDocId || !active) return;
    setLoading(true);
    setChunks([]);
    setExpandedIdx(null);
    getDocumentChunks(selectedDocId)
      .then((d) => setChunks(d.chunks || []))
      .catch(() => setChunks([]))
      .finally(() => setLoading(false));
  }, [selectedDocId, active]);

  return (
    <div className="chunk-viz-pane">
      <div className="graph-controls">
        <SearchableSelect
          options={docs.map((d) => ({ value: d.doc_id, label: d.file_name }))}
          value={selectedDocId}
          onChange={setSelectedDocId}
          placeholder="Chọn tài liệu…"
        />
        {chunks.length > 0 && (
          <span className="graph-stats">{chunks.length} chunks</span>
        )}
      </div>

      {!selectedDocId && <p className="empty-hint">Chọn tài liệu để xem chunks.</p>}
      {loading && <p className="empty-hint">Đang tải…</p>}
      {!loading && selectedDocId && chunks.length === 0 && (
        <p className="empty-hint">Không tìm thấy chunks.</p>
      )}

      <div className="chunk-cards">
        {chunks.map((chunk, idx) => {
          const isExp = expandedIdx === idx;
          const text = chunk.text || "";
          return (
            <div key={idx} className={`chunk-card${isExp ? " expanded" : ""}`}>
              <div
                className="chunk-card-header"
                onClick={() => setExpandedIdx(isExp ? null : idx)}
              >
                <span className="chunk-card-num">Chunk {idx + 1}</span>
                <span className="chunk-card-meta">
                  {text.length} ký tự · ~{Math.round(text.length / 4)} token
                </span>
                <span className="chunk-card-toggle">{isExp ? "▲" : "▼"}</span>
              </div>
              <div className="chunk-card-text">
                {isExp ? text : text.length > 220 ? text.slice(0, 220) + "…" : text}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Vector panel (wraps both sub-tabs) ────────────────────────────────────────

function VectorPanel({ active }) {
  const [subTab, setSubTab] = useState("graph");
  const [docs, setDocs] = useState([]);

  useEffect(() => {
    if (!active) return;
    getDocuments()
      .then((d) => setDocs((d.documents || []).slice().reverse()))
      .catch(() => {});
  }, [active]);

  return (
    <div className="vector-panel">
      <div className="sub-tabs">
        <button
          type="button"
          className={`sub-tab${subTab === "graph" ? " active" : ""}`}
          onClick={() => setSubTab("graph")}
        >
          Graph vector
        </button>
        <button
          type="button"
          className={`sub-tab${subTab === "chunks" ? " active" : ""}`}
          onClick={() => setSubTab("chunks")}
        >
          Trực quan hóa chunk
        </button>
      </div>

      {subTab === "graph" && (
        <VectorGraphPane docs={docs} active={active && subTab === "graph"} />
      )}
      {subTab === "chunks" && (
        <ChunkVizPane docs={docs} active={active && subTab === "chunks"} />
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function GraphPanel({ onViewDoc }) {
  const [tab, setTab] = useState("status");
  const [jobs, setJobs] = useState([]);
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [loadingGraph, setLoadingGraph] = useState(false);
  const [selectedNode, setSelectedNode] = useState(null);
  const [graphMode, setGraphMode] = useState("connected");
  const [neo4jConnected, setNeo4jConnected] = useState(null);
  const [reconnecting, setReconnecting] = useState(false);

  useEffect(() => {
    const fetch = () =>
      getGraphStatus()
        .then((d) => setJobs(Array.isArray(d) ? d : []))
        .catch(() => {});
    fetch();
    const id = setInterval(fetch, 3000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (tab !== "graph") return;
    setLoadingGraph(true);
    setSelectedNode(null);
    getGraphVisualize(graphMode)
      .then((d) => setGraphData(d))
      .catch(() => setGraphData({ nodes: [], links: [] }))
      .finally(() => setLoadingGraph(false));
  }, [tab, graphMode]);

  const handleTrigger = (docId) => {
    triggerGraphExtraction(docId).catch(() => {});
  };

  const handleNodeClick = (node) => setSelectedNode(node || null);

  const handleReconnect = async () => {
    setReconnecting(true);
    try {
      const data = await reconnectNeo4j();
      setNeo4jConnected(data.connected);
    } catch {
      setNeo4jConnected(false);
    } finally {
      setReconnecting(false);
    }
  };

  // Infer Neo4j status from jobs (any "skipped" with Neo4j error → not connected)
  const hasNeo4jError = jobs.some(
    (j) => j.status === "skipped" && j.error?.includes("Neo4j")
  );
  const showNeo4jBanner = hasNeo4jError && neo4jConnected !== true;

  const runningCount = jobs.filter((j) => j.status === "running").length;

  return (
    <div className="panel graph-panel">
      <div className="tabs">
        <button
          type="button"
          className={`tab${tab === "status" ? " active" : ""}`}
          onClick={() => setTab("status")}
        >
          Trạng thái{runningCount > 0 ? ` (${runningCount})` : ""}
        </button>
        <button
          type="button"
          className={`tab${tab === "graph" ? " active" : ""}`}
          onClick={() => setTab("graph")}
        >
          Đồ thị tri thức
        </button>
        <button
          type="button"
          className={`tab${tab === "vector" ? " active" : ""}`}
          onClick={() => setTab("vector")}
        >
          Đồ thị vector
        </button>
      </div>

      {showNeo4jBanner && (
        <div className="neo4j-banner">
          <span>Neo4j chưa kết nối — đồ thị sẽ bị bỏ qua khi ingest.</span>
          <button
            type="button"
            className="btn-reconnect"
            onClick={handleReconnect}
            disabled={reconnecting}
          >
            {reconnecting ? "Đang kết nối…" : "Kết nối lại"}
          </button>
        </div>
      )}
      {neo4jConnected === true && (
        <div className="neo4j-banner neo4j-banner-ok">
          Neo4j đã kết nối thành công.
        </div>
      )}

      {tab === "status" && (
        <StatusPane jobs={jobs} onTrigger={handleTrigger} onViewDoc={onViewDoc} />
      )}
      {tab === "graph" && (
        <GraphPane
          graphData={graphData}
          loading={loadingGraph}
          selectedNode={selectedNode}
          onNodeClick={handleNodeClick}
          mode={graphMode}
          onModeChange={setGraphMode}
          totalEntities={jobs.reduce((s, j) => s + (j.entities_extracted || 0), 0)}
          totalRelations={jobs.reduce((s, j) => s + (j.relations_extracted || 0), 0)}
        />
      )}
      {tab === "vector" && <VectorPanel active={tab === "vector"} />}
    </div>
  );
}
