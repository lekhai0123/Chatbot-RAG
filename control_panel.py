"""RAG Chatbot — Control Panel"""
import os
import shutil
import subprocess
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import scrolledtext

PROJECT_DIR  = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR  = os.path.join(PROJECT_DIR, "backend")
FRONTEND_DIR = os.path.join(PROJECT_DIR, "frontend")
CONDA_ENV    = "rag"
QDRANT_EXE   = os.path.join(PROJECT_DIR, "qdrant.exe")
APP_URL      = "http://localhost:5173"
# All services managed by docker-compose.yml — used to detect partial startup failures.
DOCKER_SERVICES = ["qdrant", "neo4j", "gotenberg"]

# ── colour tokens ────────────────────────────────────────────────────────────
C_BG     = "#1e1e2e"
C_PANEL  = "#2a2a3d"
C_BORDER = "#3d3d52"
C_FG     = "#cdd6f4"
C_MUTED  = "#6c7086"
C_GREEN  = "#a6e3a1"
C_RED    = "#f38ba8"
C_YELLOW = "#f9e2af"
C_BLUE   = "#89b4fa"


class ControlPanel:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("RAG Chatbot — Control Panel")
        self.root.configure(bg=C_BG)
        self.root.geometry("900x600")
        self.root.minsize(700, 460)

        self._procs: dict[str, subprocess.Popen | None] = {
            "qdrant": None, "backend": None, "frontend": None
        }
        self._qdrant_docker = False
        self._docker_running: set[str] = set()
        self._backend_ok = True
        self._frontend_ok = True

        self._build_ui()
        # Auto-start all services immediately
        self.root.after(300, self._start_all)
        self._poll_status()
        threading.Thread(target=self._docker_watch_loop, daemon=True).start()

    # ── UI ───────────────────────────────────────────────────────────────────

    def _build_ui(self):
        root = self.root

        # Top bar
        top = tk.Frame(root, bg=C_BG)
        top.pack(fill="x", padx=14, pady=(12, 0))
        tk.Label(top, text="RAG Chatbot", bg=C_BG, fg=C_FG,
                 font=("Segoe UI", 13, "bold")).pack(side="left")
        tk.Label(top, text="Control Panel", bg=C_BG, fg=C_MUTED,
                 font=("Segoe UI", 11)).pack(side="left", padx=(8, 0))

        # Service rows
        svc_frame = tk.Frame(root, bg=C_PANEL, bd=0, highlightthickness=1,
                             highlightbackground=C_BORDER)
        svc_frame.pack(fill="x", padx=14, pady=10)

        self._dot_vars: dict[str, tk.StringVar] = {}
        self._dot_labels: dict[str, tk.Label] = {}
        self._status_labels: dict[str, tk.Label] = {}

        services = [
            ("qdrant",   "Qdrant"),
            ("backend",  "Backend  (FastAPI :8000)"),
            ("frontend", "Frontend  (React :5173)"),
        ]
        for i, (key, label) in enumerate(services):
            row = tk.Frame(svc_frame, bg=C_PANEL)
            row.pack(fill="x", padx=12, pady=5)

            dot_var = tk.StringVar(value="●")
            dot = tk.Label(row, textvariable=dot_var, bg=C_PANEL, fg=C_MUTED,
                           font=("Segoe UI", 16), width=2)
            dot.pack(side="left")
            self._dot_vars[key] = dot_var
            self._dot_labels[key] = dot

            tk.Label(row, text=label, bg=C_PANEL, fg=C_FG,
                     font=("Segoe UI", 10), width=26, anchor="w").pack(side="left")

            status = tk.Label(row, text="Chưa khởi động", bg=C_PANEL, fg=C_MUTED,
                              font=("Segoe UI", 9), width=18, anchor="w")
            status.pack(side="left")
            self._status_labels[key] = status

            tk.Button(row, text="Restart", bg=C_BORDER, fg=C_FG,
                      relief="flat", padx=10, pady=3, cursor="hand2",
                      font=("Segoe UI", 9),
                      command=lambda k=key: self._restart(k)).pack(side="right", padx=2)

        # Action bar
        act = tk.Frame(root, bg=C_BG)
        act.pack(fill="x", padx=14, pady=(0, 8))

        def btn(parent, text, cmd, fg=C_FG, bg=C_PANEL):
            return tk.Button(parent, text=text, command=cmd,
                             bg=bg, fg=fg, relief="flat",
                             padx=12, pady=5, cursor="hand2",
                             font=("Segoe UI", 9, "bold"))

        btn(act, "▶  Start All",        self._start_all, fg=C_GREEN).pack(side="left", padx=(0, 4))
        btn(act, "■  Stop App",         self._stop_all,  fg=C_RED).pack(side="left", padx=4)
        btn(act, "↺  Restart Backend",  lambda: self._restart("backend"), fg=C_YELLOW).pack(side="left", padx=4)
        btn(act, "⬡  Clear Log",        self._clear_log, fg=C_MUTED).pack(side="left", padx=4)
        btn(act, "🌐  Mở trình duyệt",  lambda: webbrowser.open(APP_URL), fg=C_BLUE, bg=C_PANEL).pack(side="right")

        # Log area
        log_frame = tk.Frame(root, bg=C_PANEL, bd=0, highlightthickness=1,
                             highlightbackground=C_BORDER)
        log_frame.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        tk.Label(log_frame, text="Backend Log", bg=C_PANEL, fg=C_MUTED,
                 font=("Segoe UI", 9), anchor="w").pack(fill="x", padx=8, pady=(5, 2))

        self._log_box = scrolledtext.ScrolledText(
            log_frame, wrap="word", state="disabled",
            bg="#11111b", fg=C_FG, insertbackground=C_FG,
            font=("Consolas", 9), relief="flat", bd=0,
            selectbackground=C_BORDER,
        )
        self._log_box.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self._log_box.tag_config("err",  foreground=C_RED)
        self._log_box.tag_config("warn", foreground=C_YELLOW)
        self._log_box.tag_config("ok",   foreground=C_GREEN)
        self._log_box.tag_config("info", foreground=C_BLUE)
        self._log_box.tag_config("dim",  foreground=C_MUTED)

    # ── Logging ──────────────────────────────────────────────────────────────

    def _log(self, text: str, tag: str = ""):
        def _update():
            self._log_box.configure(state="normal")
            # Trim old lines to stay under 3000
            end_line = int(self._log_box.index("end-1c").split(".")[0])
            if end_line > 3000:
                self._log_box.delete("1.0", "300.0")
            self._log_box.insert("end", text + "\n", tag)
            self._log_box.see("end")
            self._log_box.configure(state="disabled")
        self.root.after(0, _update)

    def _clear_log(self):
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")

    def _classify_tag(self, line: str) -> str:
        ll = line.lower()
        if any(w in ll for w in ("error", "exception", "traceback", "critical", "failed")):
            return "err"
        if any(w in ll for w in ("warning", "warn")):
            return "warn"
        if any(w in ll for w in ("startup complete", "application startup", "uvicorn running")):
            return "ok"
        return ""

    def _stream(self, proc: subprocess.Popen, prefix: str = ""):
        try:
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line:
                    text = f"[{prefix}] {line}" if prefix else line
                    self._log(text, self._classify_tag(line))
        except Exception:
            pass

    # ── Docker status watch ──────────────────────────────────────────────────

    def _docker_running_services(self) -> set[str]:
        """Query docker-compose for services that are actually running (not just started once)."""
        try:
            result = subprocess.run(
                "docker compose ps --status running --services",
                shell=True, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=5,
            )
            return set(result.stdout.split())
        except Exception:
            return set()

    def _docker_watch_loop(self):
        """Periodically re-check real container state instead of trusting a one-time flag."""
        while True:
            if self._qdrant_docker:
                self._docker_running = self._docker_running_services()
            time.sleep(3)

    # ── Status polling ───────────────────────────────────────────────────────

    def _is_running(self, key: str) -> bool:
        if key == "qdrant" and self._qdrant_docker:
            return "qdrant" in self._docker_running
        proc = self._procs[key]
        return proc is not None and proc.poll() is None

    def _set_status(self, key: str, running: bool):
        color  = C_GREEN if running else C_RED
        text   = "Đang chạy" if running else "Đã dừng"
        self._dot_labels[key].config(fg=color)
        self._status_labels[key].config(text=text, fg=color)

    def _poll_status(self):
        for key in ("qdrant", "backend", "frontend"):
            self._set_status(key, self._is_running(key))
        self.root.after(2000, self._poll_status)

    # ── Kill helper ──────────────────────────────────────────────────────────

    def _kill(self, key: str):
        proc = self._procs[key]
        if proc and proc.poll() is None:
            try:
                subprocess.call(
                    f"taskkill /F /T /PID {proc.pid}",
                    shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                proc.wait(timeout=4)
            except Exception:
                pass
        self._procs[key] = None

    # ── Prerequisite checks ──────────────────────────────────────────────────

    def _conda_env_exists(self, env_name: str) -> bool:
        try:
            result = subprocess.run(
                "conda env list", shell=True, capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.split()[0] == env_name:
                    return True
            return False
        except Exception:
            return False

    def _check_prerequisites(self):
        """Detect missing setup steps on a fresh machine and surface a clear message
        instead of letting backend/frontend fail silently or with a cryptic error."""
        self._backend_ok = True
        self._frontend_ok = True

        if shutil.which("conda") is None:
            self._backend_ok = False
            self._log(
                "[Backend] Khong tim thay Conda. Cai Miniconda truoc: "
                "https://docs.conda.io/en/latest/miniconda.html — xem SETUP.md.", "err"
            )
        elif not self._conda_env_exists(CONDA_ENV):
            self._backend_ok = False
            self._log(
                f"[Backend] Chua co conda environment \"{CONDA_ENV}\". Tao bang: "
                f"conda create -n {CONDA_ENV} python=3.11 -y && conda activate {CONDA_ENV} "
                f"&& pip install -r backend/requirements.txt — xem SETUP.md.", "err"
            )

        if not os.path.exists(os.path.join(BACKEND_DIR, ".env")):
            self._backend_ok = False
            self._log(
                "[Backend] Chua co file backend/.env. Copy backend/.env.example "
                "thanh backend/.env va dieu chinh cho phu hop — xem SETUP.md.", "err"
            )

        if shutil.which("npm") is None:
            self._frontend_ok = False
            self._log(
                "[Frontend] Khong tim thay npm. Cai Node.js (LTS) truoc: "
                "https://nodejs.org/ — xem SETUP.md.", "err"
            )
        elif not os.path.isdir(os.path.join(FRONTEND_DIR, "node_modules")):
            self._frontend_ok = False
            self._log(
                "[Frontend] Chua co node_modules — chay 'npm install' trong thu muc "
                "frontend/ truoc khi start.", "warn"
            )

    # ── Start services ───────────────────────────────────────────────────────

    def _start_qdrant_exe_fallback(self):
        self._procs["qdrant"] = subprocess.Popen(
            f'"{QDRANT_EXE}"', shell=True, cwd=PROJECT_DIR,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._log(
            "[Qdrant] Lưu ý: chạy qdrant.exe đơn lẻ — Neo4j và Gotenberg sẽ KHÔNG "
            "chạy (đồ thị tri thức và xem trước PPTX sẽ không hoạt động).",
            "warn",
        )

    def _start_qdrant(self):
        if self._is_running("qdrant"):
            return
        docker_ok = subprocess.call(
            "docker info", shell=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ) == 0
        if docker_ok:
            self._log("[Docker] Docker khả dụng — docker compose up -d", "info")
            result = subprocess.call(
                "docker compose up -d", shell=True, cwd=PROJECT_DIR,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            running = self._docker_running_services()
            missing = [s for s in DOCKER_SERVICES if s not in running]

            if result == 0 and not missing:
                self._qdrant_docker = True
                self._docker_running = running
                self._log("[Docker] qdrant, neo4j, gotenberg đều đang chạy.", "ok")
            elif running:
                # Partial success — at least qdrant or some services came up.
                self._qdrant_docker = True
                self._docker_running = running
                self._log(
                    f"[Docker] Cảnh báo: thiếu service {', '.join(missing)} — "
                    f"kiểm tra bằng 'docker compose logs'.", "warn"
                )
            else:
                self._qdrant_docker = False
                self._log(
                    "[Docker] docker compose up -d thất bại — kiểm tra Docker Desktop "
                    "đã chạy chưa, hoặc cổng 6333/7474/7687/3000 có bị chiếm không.", "err"
                )
                if os.path.exists(QDRANT_EXE):
                    self._start_qdrant_exe_fallback()
        elif os.path.exists(QDRANT_EXE):
            self._log("[Qdrant] Docker không khả dụng — dùng qdrant.exe", "warn")
            self._start_qdrant_exe_fallback()
        else:
            self._log("[Qdrant] Không tìm thấy Docker lẫn qdrant.exe!", "err")

    def _start_backend(self):
        if self._is_running("backend"):
            return
        if not self._backend_ok:
            self._log("[Backend] Bỏ qua khởi động — thiếu điều kiện tiên quyết ở trên.", "err")
            return
        self._log("[Backend] Đang khởi động uvicorn...", "info")
        cmd = (
            f'cmd /c "call conda activate {CONDA_ENV} && '
            f'cd /d "{BACKEND_DIR}" && '
            f'python -m uvicorn app.main:app --port 8000 --log-level debug"'
        )
        proc = subprocess.Popen(
            cmd, shell=True, cwd=BACKEND_DIR,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._procs["backend"] = proc
        threading.Thread(target=self._stream, args=(proc, "Backend"), daemon=True).start()

    def _start_frontend(self):
        if self._is_running("frontend"):
            return
        if not self._frontend_ok:
            self._log("[Frontend] Bỏ qua khởi động — thiếu điều kiện tiên quyết ở trên.", "err")
            return
        self._log("[Frontend] npm run dev...", "dim")
        proc = subprocess.Popen(
            "npm run dev", shell=True, cwd=FRONTEND_DIR,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._procs["frontend"] = proc
        threading.Thread(target=self._stream, args=(proc, "Frontend"), daemon=True).start()

    # ── Actions ──────────────────────────────────────────────────────────────

    def _start_all(self):
        self._log("═══ Khởi động tất cả dịch vụ ═══", "ok")
        self._check_prerequisites()
        threading.Thread(target=self._start_qdrant,   daemon=True).start()
        threading.Thread(target=self._start_backend,  daemon=True).start()
        threading.Thread(target=self._start_frontend, daemon=True).start()
        self.root.after(6000, lambda: webbrowser.open(APP_URL))

    def _stop_all(self):
        self._log("═══ Dừng backend & frontend (Docker container vẫn chạy) ═══", "warn")
        threading.Thread(target=lambda: (self._kill("backend"), self._kill("frontend")),
                         daemon=True).start()

    def _restart(self, key: str):
        def _do():
            self._log(f"[{key}] Restart...", "warn")
            if key == "qdrant" and self._qdrant_docker:
                # taskkill doesn't apply to docker-managed containers — use compose restart.
                subprocess.call(
                    "docker compose restart", shell=True, cwd=PROJECT_DIR,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                self._docker_running = self._docker_running_services()
                self._log("[Docker] Đã restart qdrant, neo4j, gotenberg.", "ok")
                return
            self._kill(key)
            time.sleep(0.8)
            {"qdrant": self._start_qdrant,
             "backend": self._start_backend,
             "frontend": self._start_frontend}[key]()
        threading.Thread(target=_do, daemon=True).start()

    # ── Window close ─────────────────────────────────────────────────────────

    def on_close(self):
        self._kill("backend")
        self._kill("frontend")
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.iconbitmap(default="")   # suppress default icon error on some systems
    except Exception:
        pass
    app = ControlPanel(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
