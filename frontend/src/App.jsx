import { useEffect, useRef, useState } from "react";
import DocumentPanel from "./components/DocumentPanel";
import ChatPanel from "./components/ChatPanel";
import GraphPanel from "./components/GraphPanel";
import DocumentViewer from "./components/DocumentViewer";
import { checkHealth } from "./api/client";
import logoSeal from "./assets/logo/logo_1-DtpEv5Zq.png";
import logoSlogan from "./assets/logo/logo_2-dyXdh7CC.png";
import "./index.css";

const IconChat = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
  </svg>
);

const IconGraph = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>
    <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/>
    <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>
  </svg>
);

const IconDocs = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
    <polyline points="14 2 14 8 20 8"/>
    <line x1="16" y1="13" x2="8" y2="13"/>
    <line x1="16" y1="17" x2="8" y2="17"/>
  </svg>
);

const IconIngest = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
    <line x1="12" y1="11" x2="12" y2="17"/>
    <polyline points="9 14 12 11 15 14"/>
  </svg>
);

const IconChevronRight = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="9 18 15 12 9 6"/>
  </svg>
);

const IconChevronLeft = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="15 18 9 12 15 6"/>
  </svg>
);

const TABS = [
  { id: "chat",   label: "Chat",             Icon: IconChat },
  { id: "graph",  label: "Đồ thị tri thức",  Icon: IconGraph },
  { id: "docs",   label: "Xem tài liệu",     Icon: IconDocs },
  { id: "ingest", label: "Quản lý tài liệu", Icon: IconIngest },
];

const POLL_INTERVAL = 5000;

function App() {
  const [lastDocument, setLastDocument] = useState(null);
  const [mainTab, setMainTab] = useState("chat");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [backendOnline, setBackendOnline] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [viewerDoc, setViewerDoc] = useState(null);
  const wasOnlineRef = useRef(true);

  const openInViewer = (doc) => {
    setViewerDoc(doc);
    setMainTab("docs");
  };

  useEffect(() => {
    const poll = async () => {
      try {
        await checkHealth();
        if (!wasOnlineRef.current) {
          // Came back online — remount active panel to re-fetch data
          setRefreshKey(k => k + 1);
          wasOnlineRef.current = true;
        }
        setBackendOnline(true);
      } catch {
        wasOnlineRef.current = false;
        setBackendOnline(false);
      }
    };

    poll();
    const id = setInterval(poll, POLL_INTERVAL);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="app">
      <header>
        <div className="header-logo">
          <img className="header-logo-img" src={logoSeal} alt="Logo ND2" />
          <div className="header-logo-text">
            <h1>BỆNH VIỆN NHI ĐỒNG 2</h1>
            <img src={logoSlogan} alt="logo bệnh viện Nhi Đồng 2" className="img-fix" />
          </div>
        </div>
        <div className="header-right">
          {!backendOnline && (
            <div className="backend-banner">
              <span className="backend-banner-dot" />
              Đang kết nối backend…
            </div>
          )}
          {lastDocument && (
            <div className="badge">{lastDocument.file_name}</div>
          )}
        </div>
      </header>

      <main>
        <nav className={`app-sidebar${sidebarOpen ? " open" : ""}`}>
          <div className="sidebar-tabs">
            {TABS.map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                className={`sidebar-tab${mainTab === id ? " active" : ""}`}
                onClick={() => setMainTab(id)}
                title={!sidebarOpen ? label : undefined}
              >
                <span className="sidebar-icon"><Icon /></span>
                <span className="sidebar-label">{label}</span>
              </button>
            ))}
          </div>
          <button
            type="button"
            className="sidebar-toggle"
            onClick={() => setSidebarOpen(o => !o)}
            title={sidebarOpen ? "Thu gọn" : "Mở rộng"}
          >
            {sidebarOpen ? <IconChevronLeft /> : <IconChevronRight />}
          </button>
        </nav>

        <div className="content-area">
          {mainTab === "chat"   && <ChatPanel   key={refreshKey} />}
          {mainTab === "graph"  && <GraphPanel  key={refreshKey} onViewDoc={openInViewer} />}
          {mainTab === "docs"   && <DocumentViewer key={refreshKey} initialDoc={viewerDoc} />}
          {mainTab === "ingest" && <DocumentPanel onIngested={setLastDocument} onDeleted={() => setRefreshKey(k => k + 1)} onViewDoc={openInViewer} />}
        </div>
      </main>
    </div>
  );
}

export default App;
