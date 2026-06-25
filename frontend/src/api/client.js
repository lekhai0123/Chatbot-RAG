import axios from "axios";

const api = axios.create({
  baseURL: "http://localhost:8000/api"
});

// ── Documents ─────────────────────────────────────────────────────────────────

export const getDocuments = async () => {
  const response = await api.get("/documents");
  return response.data;
};

export const ingestText = async ({ fileName, text }) => {
  const response = await api.post("/documents/text", { file_name: fileName, text });
  return response.data;
};

export const uploadDocument = async ({ file, parser = "fast" }) => {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("parser", parser);
  const response = await api.post("/documents/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" }
  });
  return response.data;
};

export const deleteDocument = async ({ docId }) => {
  const response = await api.delete(`/documents/${docId}`);
  return response.data;
};

export const restoreDocument = async (docId) => {
  const response = await api.post(`/documents/${docId}/restore`);
  return response.data;
};

export const permanentDeleteDocument = async (docId) => {
  const response = await api.delete(`/documents/${docId}/permanent`);
  return response.data;
};

export const getTrash = async () => {
  const response = await api.get("/documents/trash");
  return response.data;
};

export const resetAllDocuments = async () => {
  const response = await api.delete("/documents");
  return response.data;
};

export const getDocumentChunks = async (docId) => {
  const response = await api.get(`/documents/${docId}/chunks`);
  return response.data;
};

export const getDocumentFileUrl = (docId) =>
  `http://localhost:8000/api/documents/${docId}/file`;

export const getDocumentPreviewUrl = (docId) =>
  `http://localhost:8000/api/documents/${docId}/preview`;

// ── Chat ──────────────────────────────────────────────────────────────────────

export const sendChatMessage = async ({ question, topK = 5, sessionId = null }) => {
  const response = await api.post("/chat", {
    question,
    top_k: topK,
    session_id: sessionId
  });
  return response.data;
};

export const sendChatMessageStream = async function* ({ question, topK = 5, sessionId = null }) {
  const response = await fetch("http://localhost:8000/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, top_k: topK, session_id: sessionId })
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (line.startsWith("data: ")) {
        try {
          yield JSON.parse(line.slice(6));
        } catch { /* skip malformed */ }
      }
    }
  }
};

export const getChatSessions = async () => {
  const response = await api.get("/chat/sessions");
  return response.data;
};

export const createChatSession = async (title = null) => {
  const response = await api.post("/chat/sessions", title ? { title } : {});
  return response.data;
};

export const getChatSession = async (sessionId) => {
  const response = await api.get(`/chat/sessions/${sessionId}`);
  return response.data;
};

export const deleteChatSession = async (sessionId) => {
  const response = await api.delete(`/chat/sessions/${sessionId}`);
  return response.data;
};

// ── Retrieve debug ────────────────────────────────────────────────────────────

export const retrieveDebug = async ({ question, topK = 5 }) => {
  const response = await api.post("/retrieve/debug", { question, top_k: topK });
  return response.data;
};

// ── Graph ─────────────────────────────────────────────────────────────────────

export const getGraphStatus = async () => {
  const response = await api.get("/graph/status");
  return response.data;
};

export const getGraphStatusByDoc = async (docId) => {
  const response = await api.get(`/graph/status/${docId}`);
  return response.data;
};

export const triggerGraphExtraction = async (docId) => {
  const response = await api.post(`/graph/extract/${docId}`);
  return response.data;
};

export const reconnectNeo4j = async () => {
  const response = await api.post("/graph/reconnect");
  return response.data;
};

export const getGraphVisualize = async (mode = "connected") => {
  const response = await api.get("/graph/visualize", { params: { mode } });
  return response.data;
};

export const getVectorSimilarity = async ({
  docId = null,
  maxPoints = 150,
  threshold = 0.70,
  topKNeighbors = 5,
} = {}) => {
  const params = { max_points: maxPoints, threshold, top_k_neighbors: topKNeighbors };
  if (docId) params.doc_id = docId;
  const response = await api.get("/graph/vector-similarity", { params });
  return response.data;
};

// ── Health ────────────────────────────────────────────────────────────────────

export const checkHealth = () =>
  api.get("/health", { timeout: 3000 }).then(r => r.data);

export default api;
