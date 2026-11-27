"""Build a single self-contained Windows executable (GPUR_Studio_Node.exe) using PyInstaller.

Bundles:
  - agent/standalone_launcher.py + node_agent.py + tcp_client.py + websockets
  - engine/engine_cpu.exe (statically linked C++17 + OpenMP + Winsock2)
  - worker/public/{index.html,styles.css,app.js,viewport3d.js} (excludes gpu-render-cluster.zip)
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def _read_dev_vars_token(repo: Path) -> str:
    dev_vars = repo / "worker" / ".dev.vars"
    if not dev_vars.is_file():
        return ""
    for line in dev_vars.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip().startswith("NODE_AUTH_TOKEN="):
            return line.split("=", 1)[1].strip()
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build standalone GPUR_Studio_Node.exe")
    parser.add_argument(
        "--embed-token",
        action="store_true",
        help="Embed NODE_AUTH_TOKEN from worker/.dev.vars inside the compiled .exe (never committed to git)",
    )
    args = parser.parse_args()

    repo = Path(__file__).resolve().parent.parent
    engine_exe = repo / "engine" / "engine_cpu.exe"
    public_src = repo / "worker" / "public"
    if not engine_exe.is_file():
        raise SystemExit(f"[ERROR] {engine_exe} not found. Build it first via engine/build_windows.bat.")

    build_root = repo / "agent" / "_pyinstaller_build"
    stage_public = build_root / "public"
    dist_dir = repo / "dist"
    if build_root.exists():
        shutil.rmtree(build_root)
    stage_public.mkdir(parents=True, exist_ok=True)
    dist_dir.mkdir(parents=True, exist_ok=True)

    # Copy only web UI assets (exclude gpu-render-cluster.zip)
    for fname in ("index.html", "styles.css", "app.js", "viewport3d.js"):
        src = public_src / fname
        if not src.is_file():
            raise SystemExit(f"[ERROR] Missing UI asset: {src}")
        shutil.copy2(src, stage_public / fname)

    extra_data: list[str] = []
    if args.embed_token:
        tok = _read_dev_vars_token(repo)
        if not tok:
            raise SystemExit("[ERROR] --embed-token requested, but NODE_AUTH_TOKEN not found in worker/.dev.vars")
        tok_file = build_root / "embedded_token.txt"
        tok_file.write_text(tok + "\n", encoding="utf-8")
        extra_data.extend(["--add-data", f"{tok_file};."])
        print("[Build] Embedding local NODE_AUTH_TOKEN inside binary (gitignored).", flush=True)

    excludes = [
        "numpy", "PIL", "Pillow", "tkinter", "matplotlib", "scipy", "pandas",
        "cryptography", "pytest", "reportlab", "IPython", "cv2", "torch",
    ]
    exclude_flags: list[str] = []
    for mod in excludes:
        exclude_flags.extend(["--exclude-module", mod])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        "GPUR_Studio_Node",
        "--paths",
        str(repo / "agent"),
        "--add-binary",
        f"{engine_exe};.",
        "--add-data",
        f"{stage_public};public",
        *extra_data,
        "--hidden-import",
        "websockets",
        "--hidden-import",
        "websockets.asyncio",
        "--hidden-import",
        "websockets.asyncio.client",
        "--hidden-import",
        "websockets.legacy",
        "--hidden-import",
        "websockets.legacy.client",
        *exclude_flags,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_root / "work"),
        "--specpath",
        str(build_root),
        str(repo / "agent" / "standalone_launcher.py"),
    ]

    print("[Build] Running PyInstaller...", flush=True)
    res = subprocess.run(cmd, cwd=str(repo))
    if res.returncode != 0:
        raise SystemExit(res.returncode)

    out_exe = dist_dir / "GPUR_Studio_Node.exe"
    size_mb = out_exe.stat().st_size / (1024 * 1024)
    print(f"\n[Build] SUCCESS: {out_exe} ({size_mb:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
