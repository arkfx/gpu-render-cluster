"""All-in-one standalone launcher for GPUR Studio (Windows single-file .exe).

Bundles:
  - engine_cpu.exe (C++17 + OpenMP + Winsock2 TCP server)
  - node_agent.py  (Cloudflare WSS bridge + Plan B Offline UI)
  - worker/public/ (Full Web UI for 100% offline fallback)

Supports:
  [1] Cloudflare Cluster Mode (connects CPU node to live dashboard)
  [2] Offline Local Mode      (Plan B: opens local UI at http://127.0.0.1:8000)
  [3] Hybrid Mode             (BOTH Cloudflare Cluster + Local Offline UI simultaneously!)
  [4] Engine Self-Test        (Validates C++/OpenMP scenes, buckets, NLM & Bloom)
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import ctypes
import os
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from node_agent import create_offline_server, resolve_public_dir, run_cluster_agent
from tcp_client import ping_engine

DEFAULT_WORKER_URL = "wss://gpu-render-cluster.arkfx.workers.dev/ws/node"
DEFAULT_DASHBOARD_URL = "https://gpu-render-cluster.arkfx.workers.dev"


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resolve_engine_binary() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "engine_cpu.exe"
        if candidate.is_file():
            return candidate
    repo_root = Path(__file__).resolve().parent.parent
    for rel in ("engine/engine_cpu.exe", "engine_cpu.exe"):
        candidate = repo_root / rel
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "engine_cpu.exe não encontrado. Compile primeiro com engine/build_windows.bat."
    )


def _find_free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return preferred


def _load_saved_token() -> str:
    env_tok = os.environ.get("NODE_AUTH_TOKEN", "").strip()
    if env_tok:
        return env_tok
    candidates = [_app_dir() / "token.txt", _app_dir() / ".gpur_token"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "embedded_token.txt")
    for p in candidates:
        if p.is_file():
            tok = p.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
            if tok and tok[0].strip():
                return tok[0].strip()
    return ""


def _prompt_token_if_needed(existing: str) -> str:
    if existing:
        return existing
    print()
    print("[Auth] Informe o NODE_AUTH_TOKEN (o mesmo token configurado no Colab/Cloudflare).")
    print("       Dica: você pode salvar em 'token.txt' ao lado deste .exe para não digitar de novo.")
    while True:
        tok = input("  NODE_AUTH_TOKEN: ").strip()
        if tok:
            break
        print("  Token vazio. Tente novamente.")
    ans = input("  Salvar em token.txt nesta pasta? [S/n]: ").strip().lower()
    if ans in ("", "s", "sim", "y", "yes"):
        try:
            (_app_dir() / "token.txt").write_text(tok + "\n", encoding="utf-8")
            print(f"  [OK] Salvo em {_app_dir() / 'token.txt'}")
        except OSError as exc:
            print(f"  [Aviso] Não foi possível salvar token.txt: {exc}")
    return tok


def _attach_kill_on_close_job(pid: int) -> int | None:
    """On Windows, bind child process to a Job Object so the kernel kills it if we exit/crash."""
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_TERMINATE = 0x0001

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
            )]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        kernel32.OpenProcess.restype = ctypes.c_void_p
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            ctypes.c_void_p(job),
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            kernel32.CloseHandle(ctypes.c_void_p(job))
            return None
        hproc = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not hproc:
            kernel32.CloseHandle(ctypes.c_void_p(job))
            return None
        try:
            if not kernel32.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(hproc)):
                kernel32.CloseHandle(ctypes.c_void_p(job))
                return None
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(hproc))
        return int(job)
    except Exception:
        return None


class EngineManager:
    """Starts and cleanly stops the bundled engine_cpu.exe subprocess."""

    def __init__(self, binary_path: Path, host: str, port: int) -> None:
        self.binary_path = binary_path
        self.host = host
        self.port = port
        self.proc: subprocess.Popen[bytes] | None = None
        self._job_handle: int | None = None

    def start(self) -> dict:
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [str(self.binary_path), "--host", self.host, "--port", str(self.port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        self._job_handle = _attach_kill_on_close_job(self.proc.pid)
        atexit.register(self.stop)

        deadline = time.monotonic() + 10.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"engine_cpu.exe encerrou prematuramente (código {self.proc.returncode}).")
            try:
                return ping_engine(self.host, self.port)
            except Exception as exc:
                last_err = exc
                time.sleep(0.15)
        raise RuntimeError(f"Timeout aguardando engine_cpu.exe na porta {self.port}: {last_err}")

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            except Exception:
                pass
        job = self._job_handle
        self._job_handle = None
        if job and os.name == "nt":
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(job))
            except Exception:
                pass


def _print_banner(info: dict, engine_port: int, worker_url: str) -> None:
    threads = info.get("cpuThreads", os.cpu_count() or 1)
    modes = ", ".join(info.get("capabilities", []))
    print("=" * 64)
    print("  GPUR Studio — Executável Tudo-em-Um (CPU OpenMP + Offline UI)")
    print("=" * 64)
    print(f"  Motor C++17 ativo : 127.0.0.1:{engine_port} ({threads} threads | {modes})")
    print(f"  Painel Cloudflare : {DEFAULT_DASHBOARD_URL}")
    print(f"  WebSocket Cluster : {worker_url}")
    print("=" * 64)


def _run_selftest(engine_bin: Path) -> int:
    print(f"\n[Self-Test] Executando {engine_bin.name} --self-test ...\n", flush=True)
    res = subprocess.run([str(engine_bin), "--self-test"])
    print(f"\n[Self-Test] Finalizado com código {res.returncode}.", flush=True)
    return res.returncode


def _start_offline_thread(args: argparse.Namespace, open_browser: bool) -> tuple[object, threading.Thread, str]:
    server = create_offline_server(args)
    url = f"http://127.0.0.1:{args.http_port}"
    t = threading.Thread(target=server.serve_forever, name="OfflineUI", daemon=True)
    t.start()
    print(f"[OfflineUI] Painel local 100% offline ativo em: {url}", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    return server, t, url


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GPUR Studio — Nó CPU Tudo-em-Um (Cloudflare Cluster + Modo Offline Local)"
    )
    parser.add_argument(
        "--mode",
        choices=["menu", "online", "offline", "both", "selftest"],
        default="menu",
        help="Modo de execução (padrão: menu interativo)",
    )
    parser.add_argument("--worker-url", default=DEFAULT_WORKER_URL, help="URL WSS do Cloudflare Worker")
    parser.add_argument("--token", default="", help="NODE_AUTH_TOKEN para conectar na Cloudflare")
    parser.add_argument("--node-id", default=f"cpu-{platform.node().lower()}", help="ID do nó no cluster")
    parser.add_argument("--label", default="", help="Nome exibido no dashboard")
    parser.add_argument("--engine-port", type=int, default=9000, help="Porta TCP interna do engine_cpu.exe")
    parser.add_argument("--http-port", type=int, default=8000, help="Porta HTTP do Modo Offline Local")
    parser.add_argument("--no-browser", action="store_true", help="Não abrir o navegador automaticamente")
    args = parser.parse_args()

    engine_bin = _resolve_engine_binary()
    public_dir = resolve_public_dir()

    if args.mode == "selftest":
        code = _run_selftest(engine_bin)
        sys.exit(code)

    engine_port = _find_free_port(args.engine_port)
    mgr = EngineManager(engine_bin, "127.0.0.1", engine_port)

    def _sig_handler(_signum: int, _frame: object) -> None:
        mgr.stop()
        raise KeyboardInterrupt()

    signal.signal(signal.SIGINT, _sig_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig_handler)

    try:
        info = mgr.start()
    except Exception as exc:
        print(f"[ERRO] Falha ao iniciar motor C++17: {exc}", flush=True)
        if args.mode == "menu":
            input("\nPressione ENTER para sair...")
        sys.exit(1)

    threads = info.get("cpuThreads", os.cpu_count() or 1)
    if not args.label:
        args.label = f"PC Local (CPU OpenMP {threads}T)"

    chosen = args.mode
    if chosen == "menu":
        _print_banner(info, engine_port, args.worker_url)
        print()
        print("  Escolha o modo de operação:")
        print("    [1] Conectar na Cloudflare (Cluster Remoto + GPU Colab)")
        print("    [2] Modo Offline Local     (Plano B — 100% sem internet)")
        print("    [3] Modo Híbrido           (Cloudflare + Painel Offline ao mesmo tempo)")
        print("    [4] Autoteste C++/OpenMP   (Validação rápida do motor)")
        print("    [0] Sair")
        print()
        choice = input("  Opção [1]: ").strip() or "1"
        mapping = {"1": "online", "2": "offline", "3": "both", "4": "selftest", "0": "exit"}
        chosen = mapping.get(choice, "online")

    if chosen == "exit":
        mgr.stop()
        return

    if chosen == "selftest":
        mgr.stop()
        _run_selftest(engine_bin)
        if args.mode == "menu":
            input("\nPressione ENTER para sair...")
        return

    http_port = _find_free_port(args.http_port)
    agent_args = argparse.Namespace(
        worker_url=args.worker_url,
        token=args.token or _load_saved_token(),
        node_id=args.node_id,
        label=args.label,
        restrict_modes="",
        engine_host="127.0.0.1",
        engine_port=engine_port,
        http_port=http_port,
        public_dir=str(public_dir),
    )

    offline_server = None
    try:
        if chosen == "offline":
            print("\n[Modo Offline] Iniciando painel local (zero dependência de internet)...", flush=True)
            offline_server, _, url = _start_offline_thread(agent_args, open_browser=not args.no_browser)
            print(f"[Modo Offline] Pronto! Abra {url} no navegador. Pressione Ctrl+C para encerrar.\n", flush=True)
            while True:
                time.sleep(0.5)

        elif chosen in ("online", "both"):
            agent_args.token = _prompt_token_if_needed(agent_args.token)
            if chosen == "both":
                offline_server, _, url = _start_offline_thread(agent_args, open_browser=False)
                print(f"[Modo Híbrido] Plano B offline pronto em {url} caso a internet caia!", flush=True)
            print(f"\n[Cluster] Conectando '{agent_args.label}' na Cloudflare...", flush=True)
            print(f"[Cluster] Dashboard online: {DEFAULT_DASHBOARD_URL}", flush=True)
            print("[Cluster] Pressione Ctrl+C ou feche esta janela para desconectar.\n", flush=True)
            asyncio.run(run_cluster_agent(agent_args))

    except KeyboardInterrupt:
        print("\n[GPUR] Encerrando nó local...", flush=True)
    finally:
        if offline_server is not None:
            try:
                offline_server.shutdown()
                offline_server.server_close()
            except Exception:
                pass
        mgr.stop()
        print("[GPUR] Motor C++ encerrado com segurança.", flush=True)


if __name__ == "__main__":
    main()
