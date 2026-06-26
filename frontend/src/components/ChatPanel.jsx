import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import {
  sendChatMessageStream,
  getChatSessions,
  getChatSession,
  deleteChatSession
} from "../api/client";

const IconSend = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
    <path d="M12 4l8 8h-5v8H9v-8H4l8-8z"/>
  </svg>
);

const IconSettings = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="3"/>
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>
  </svg>
);

const IconEdit = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
    <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
  </svg>
);

const IconResend = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="1 4 1 10 7 10"/>
    <path d="M3.51 15a9 9 0 1 0 .49-4.46"/>
  </svg>
);

const IconHistory = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <line x1="4" y1="6" x2="20" y2="6"/>
    <line x1="4" y1="12" x2="20" y2="12"/>
    <line x1="4" y1="18" x2="14" y2="18"/>
  </svg>
);

function SessionSidebar({ sessions, activeId, onSelect, onCreate, onDelete, open, onClose }) {
  return (
    <>
      {open && <div className="mobile-drawer-backdrop" onClick={onClose} />}
      <aside className={`sessions-sidebar${open ? " open" : ""}`}>
      <div className="sessions-header">
        <span>Lịch sử</span>
        <button type="button" className="btn-new-session" onClick={onCreate} title="Cuộc trò chuyện mới">
          +
        </button>
      </div>
      <ul className="sessions-list">
        {sessions.length === 0 && (
          <li className="sessions-empty">Chưa có cuộc trò chuyện nào.</li>
        )}
        {sessions.map((s) => (
          <li
            key={s.session_id}
            className={`session-item${s.session_id === activeId ? " active" : ""}`}
          >
            <button
              type="button"
              className="session-title-btn"
              onClick={() => onSelect(s.session_id)}
            >
              <span className="session-title">{s.title || "Cuộc trò chuyện mới"}</span>
              <span className="session-date">
                {new Date(s.updated_at).toLocaleDateString("vi-VN")}
              </span>
            </button>
            <button
              type="button"
              className="session-delete-btn"
              title="Xóa"
              onClick={(e) => { e.stopPropagation(); onDelete(s.session_id); }}
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      </aside>
    </>
  );
}

function ChatPanel() {
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState(5);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [editingIndex, setEditingIndex] = useState(null);
  const [editContent, setEditContent] = useState("");
  const [sessionsOpen, setSessionsOpen] = useState(false);

  const bottomRef = useRef(null);
  const textareaRef = useRef(null);
  const settingsRef = useRef(null);
  const rafRef = useRef(null);

  const loadSessions = async () => {
    try {
      const data = await getChatSessions();
      setSessions(data.sessions || []);
    } catch { /* ignore */ }
  };

  useEffect(() => {
    getChatSessions()
      .then((data) => setSessions(data.sessions || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    if (!settingsOpen) return;
    const handle = (e) => {
      if (!settingsRef.current?.contains(e.target)) setSettingsOpen(false);
    };
    document.addEventListener("mousedown", handle);
    return () => document.removeEventListener("mousedown", handle);
  }, [settingsOpen]);

  const selectSession = async (sessionId) => {
    setActiveSessionId(sessionId);
    setEditingIndex(null);
    setError("");
    setSessionsOpen(false);
    try {
      const data = await getChatSession(sessionId);
      setMessages(data.messages || []);
    } catch {
      setMessages([]);
    }
  };

  const handleNewSession = () => {
    setActiveSessionId(null);
    setMessages([]);
    setEditingIndex(null);
    setError("");
    setSessionsOpen(false);
  };

  const handleDeleteSession = async (sessionId) => {
    try {
      await deleteChatSession(sessionId);
      if (sessionId === activeSessionId) {
        setActiveSessionId(null);
        setMessages([]);
      }
      await loadSessions();
    } catch { /* ignore */ }
  };

  const autoResize = (ta) => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(() => {
      if (!ta.isConnected) return;
      ta.style.height = "auto";
      ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
    });
  };

  const resetTextarea = () => {
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  };

  const handleQuestionChange = (e) => {
    setQuestion(e.target.value);
    autoResize(e.target);
  };

  // Core stream runner. truncateFromIndex: keep messages[0..truncateFromIndex] (user msg),
  // replace its content with questionText, then stream assistant reply.
  // If null, append a new user message instead.
  const runStream = async (questionText, truncateFromIndex = null) => {
    if (loading) return;
    setLoading(true);
    setError("");
    setEditingIndex(null);

    setMessages((prev) => {
      let base;
      if (truncateFromIndex !== null) {
        base = prev.slice(0, truncateFromIndex + 1).map((m, i) =>
          i === truncateFromIndex ? { ...m, content: questionText } : m
        );
      } else {
        base = [...prev, {
          role: "user", content: questionText, created_at: new Date().toISOString()
        }];
      }
      return [...base, {
        role: "assistant", content: "", sources: [], metrics: null,
        streaming: true, created_at: new Date().toISOString()
      }];
    });

    try {
      const stream = sendChatMessageStream({
        question: questionText,
        topK: Number(topK),
        sessionId: activeSessionId
      });

      for await (const event of stream) {
        if (event.type === "meta") {
          if (event.session_id && event.session_id !== activeSessionId) {
            setActiveSessionId(event.session_id);
          }
          setMessages((prev) => {
            const updated = [...prev];
            updated[updated.length - 1] = { ...updated[updated.length - 1], sources: event.sources || [] };
            return updated;
          });
        } else if (event.type === "token") {
          setMessages((prev) => {
            const updated = [...prev];
            const last = updated[updated.length - 1];
            updated[updated.length - 1] = { ...last, content: last.content + event.content };
            return updated;
          });
        } else if (event.type === "done") {
          setMessages((prev) => {
            const updated = [...prev];
            const last = updated[updated.length - 1];
            updated[updated.length - 1] = { ...last, metrics: event.metrics, streaming: false };
            return updated;
          });
        } else if (event.type === "error") {
          setError(event.message || "LM Studio không phản hồi.");
          setMessages((prev) => prev.filter((m) => !m.streaming));
        }
      }

      await loadSessions();
    } catch {
      setError("Không thể gửi câu hỏi. Kiểm tra backend hoặc LM Studio.");
      setMessages((prev) => prev.filter((m) => !m.streaming));
    } finally {
      setLoading(false);
    }
  };

  const handleSend = async () => {
    if (!question.trim() || loading) return;
    const currentQuestion = question;
    setQuestion("");
    resetTextarea();
    await runStream(currentQuestion);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleStartEdit = (index) => {
    setEditingIndex(index);
    setEditContent(messages[index].content);
  };

  const handleCancelEdit = () => {
    setEditingIndex(null);
    setEditContent("");
  };

  const handleEditSave = (index) => {
    if (!editContent.trim() || loading) return;
    runStream(editContent.trim(), index);
  };

  const handleEditKeyDown = (index, e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleEditSave(index); }
    if (e.key === "Escape") handleCancelEdit();
  };

  const handleResend = (index) => {
    if (loading) return;
    runStream(messages[index].content, index);
  };

  const canSend = question.trim().length > 0 && !loading;

  return (
    <div className="panel chat-panel">
      <SessionSidebar
        sessions={sessions}
        activeId={activeSessionId}
        onSelect={selectSession}
        onCreate={handleNewSession}
        onDelete={handleDeleteSession}
        open={sessionsOpen}
        onClose={() => setSessionsOpen(false)}
      />

      <div className="chat-main">
        <button
          type="button"
          className="btn-mobile-history"
          onClick={() => setSessionsOpen(true)}
          title="Lịch sử trò chuyện"
        >
          <IconHistory /> Lịch sử
        </button>
        <div className="messages">
          {messages.length === 0 && !loading && (
            <div className="empty">
              {activeSessionId
                ? "Cuộc trò chuyện trống."
                : "Ingest tài liệu rồi đặt câu hỏi để kiểm tra RAG."}
            </div>
          )}

          {messages.map((message, index) => (
            <div key={index} className={`message ${message.role}${editingIndex === index ? " is-editing" : ""}`}>
              <div className="message-role">
                {message.role === "user" ? "Bạn" : "Trợ lý"}
              </div>

              {message.role === "user" && editingIndex === index ? (
                <div className="msg-edit-wrapper">
                  <textarea
                    className="msg-edit-textarea"
                    value={editContent}
                    onChange={(e) => {
                      setEditContent(e.target.value);
                      const ta = e.target;
                      ta.style.height = "auto";
                      ta.style.height = Math.min(ta.scrollHeight, 130) + "px";
                    }}
                    onKeyDown={(e) => handleEditKeyDown(index, e)}
                    ref={(ta) => {
                      if (!ta) return;
                      ta.style.height = "auto";
                      ta.style.height = Math.min(ta.scrollHeight, 130) + "px";
                      ta.focus();
                    }}
                  />
                  <div className="msg-edit-actions">
                    <button
                      type="button"
                      className="btn-edit-save"
                      onClick={() => handleEditSave(index)}
                      disabled={!editContent.trim() || loading}
                    >
                      Lưu &amp; Gửi
                    </button>
                    <button
                      type="button"
                      className="btn-edit-cancel"
                      onClick={handleCancelEdit}
                    >
                      Hủy
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <div className="message-bubble">
                    {message.streaming && message.content === "" ? (
                      <div className="thinking"><span /><span /><span /></div>
                    ) : (
                      <div className="message-content">
                        {message.role === "assistant"
                          ? <Markdown remarkPlugins={[remarkMath]} rehypePlugins={[rehypeKatex]}>{message.content}</Markdown>
                          : message.content}
                        {message.streaming && <span className="streaming-cursor" />}
                      </div>
                    )}
                  </div>

                  {message.role === "user" && !message.streaming && editingIndex === null && (
                    <div className="msg-actions">
                      <button
                        type="button"
                        className="btn-msg-action"
                        title="Chỉnh sửa"
                        onClick={() => handleStartEdit(index)}
                        disabled={loading}
                      >
                        <IconEdit />
                      </button>
                      <button
                        type="button"
                        className="btn-msg-action"
                        title="Gửi lại"
                        onClick={() => handleResend(index)}
                        disabled={loading}
                      >
                        <IconResend />
                      </button>
                    </div>
                  )}

                  {!message.streaming && (
                    <>
                      <div className="message-meta">
                        {message.metrics?.llm_time_sec !== undefined && (
                          <span>{message.metrics.llm_time_sec}s</span>
                        )}
                        {message.created_at && (
                          <span>{new Date(message.created_at).toLocaleString("vi-VN")}</span>
                        )}
                      </div>
                    </>
                  )}
                </>
              )}
            </div>
          ))}

          <div ref={bottomRef} />
        </div>

        <div className="chat-input-area">
          {error && <div className="chat-input-error">{error}</div>}

          <div className="chat-input-bar">
            <div className="chat-settings-container" ref={settingsRef}>
              <button
                type="button"
                className={`btn-chat-settings${settingsOpen ? " active" : ""}`}
                onClick={() => setSettingsOpen(o => !o)}
                title="Cài đặt"
              >
                <IconSettings />
              </button>
              {settingsOpen && (
                <div className="chat-settings-popup">
                  <label>Top K</label>
                  <input
                    type="number"
                    min="1"
                    max="20"
                    value={topK}
                    onChange={(e) => setTopK(e.target.value)}
                  />
                </div>
              )}
            </div>

            <textarea
              ref={textareaRef}
              value={question}
              onChange={handleQuestionChange}
              onKeyDown={handleKeyDown}
              placeholder="Nhập câu hỏi… (Enter gửi · Shift+Enter xuống dòng)"
              rows={1}
            />

            <button
              type="button"
              className="btn-send-icon"
              onClick={handleSend}
              disabled={!canSend}
              title="Gửi"
            >
              <IconSend />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default ChatPanel;
