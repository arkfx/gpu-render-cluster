"""Outbound WebSocket bridge (Cloudflare Worker <-> local C++ TCP Engine) + Offline UI fallback."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import os
import platform
import sqlite3
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tcp_client import ping_engine, run_job_tcp

MAX_WS_SAFE_BYTES = 700_000  # Keep well below Cloudflare's 1 MiB WebSocket message limit


def _encode_b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii") if data else ""


async def run_cluster_agent(args: argparse.Namespace) -> None:
    try:
        import websockets
    except ImportError:
        print("[ERROR] Missing 'websockets' package. Run: pip install -r agent/requirements.txt")
        sys.exit(1)

    backoff = 1.0
    while True:
        try:
            info = await asyncio.to_thread(ping_engine, args.engine_host, args.engine_port)
        except Exception as exc:
            print(f"[Agent] Waiting for local TCP engine at {args.engine_host}:{args.engine_port} ({exc})...")
            await asyncio.sleep(2.0)
            continue

        caps = info["capabilities"]
        if args.restrict_modes:
            allowed = {m.strip() for m in args.restrict_modes.split(",") if m.strip()}
            caps = [c for c in caps if c in allowed] or caps

        has_cuda = any(m.startswith("cuda_") for m in caps)
        hw_label = args.label or (f"GPU Node ({info['deviceName']})" if has_cuda else f"CPU Node ({info['deviceName']})")

        parsed = urllib.parse.urlparse(args.worker_url)
        qs = urllib.parse.parse_qs(parsed.query)
        qs["token"] = [args.token]
        qs["nodeId"] = [args.node_id]
        ws_url = urllib.parse.urlunparse(
            parsed._replace(query=urllib.parse.urlencode(qs, doseq=True))
        )

        print(f"[Agent] Connecting to {parsed.scheme}://{parsed.netloc}{parsed.path} as '{args.node_id}' ({hw_label}) | modes={caps}", flush=True)

        try:
            async with websockets.connect(
                ws_url,
                max_size=2 * 1024 * 1024,
                ping_interval=10,
                ping_timeout=10,
            ) as ws:
                backoff = 1.0
                await ws.send(
                    json.dumps(
                        {
                            "type": "register",
                            "nodeId": args.node_id,
                            "label": hw_label,
                            "deviceName": info["deviceName"],
                            "capabilities": caps,
                            "hasCuda": has_cuda,
                            "cpuThreads": info["cpuThreads"],
                            "platform": f"{platform.system()} {platform.machine()}",
                        }
                    )
                )
                print(f"[Agent] Registered successfully! Ready for jobs.", flush=True)
                engine_sem = asyncio.Semaphore(1)
                active_tasks: set[asyncio.Task[Any]] = set()

                async def process_job(job_msg: dict[str, Any]) -> None:
                    job_id = job_msg["jobId"]
                    race_id = job_msg.get("raceId")
                    job_type = job_msg.get("jobType", "path_trace")
                    params = job_msg.get("params", {})
                    img_b64 = job_msg.get("imageB64", "")
                    img_bytes = base64.b64decode(img_b64) if img_b64 else b""

                    is_tile = int(params.get("tileW", 0)) > 0 and int(params.get("tileH", 0)) > 0
                    try:
                        # Hold engine_sem ONLY during C++ TCP execution so base64 + WSS upload
                        # overlaps with the next prefetched bucket on the GPU/CPU!
                        async with engine_sem:
                            print(
                                f"[Agent] Executing job {job_id[:8]} type={job_type} mode={params.get('mode')} "
                                f"res={params.get('width')}x{params.get('height')} spp={params.get('spp')}",
                                flush=True,
                            )
                            if not is_tile:
                                await ws.send(
                                    json.dumps(
                                        {
                                            "type": "job_started",
                                            "jobId": job_id,
                                            "raceId": race_id,
                                            "nodeId": args.node_id,
                                            "mode": params.get("mode"),
                                        }
                                    )
                                )
                            res = await asyncio.to_thread(
                                run_job_tcp,
                                args.engine_host,
                                args.engine_port,
                                job_type,
                                params,
                                img_bytes,
                            )

                        raw_b64 = _encode_b64(res["rawJpeg"])
                        dn_b64 = _encode_b64(res["denoisedJpeg"])

                        if len(raw_b64) + len(dn_b64) > MAX_WS_SAFE_BYTES and raw_b64 and dn_b64:
                            await ws.send(
                                json.dumps(
                                    {
                                        "type": "job_image_part",
                                        "jobId": job_id,
                                        "part": "raw",
                                        "dataB64": raw_b64,
                                    }
                                )
                            )
                            raw_b64_inline = ""
                        else:
                            raw_b64_inline = raw_b64

                        await ws.send(
                            json.dumps(
                                {
                                    "type": "job_result",
                                    "jobId": job_id,
                                    "raceId": race_id,
                                    "nodeId": args.node_id,
                                    "nodeLabel": hw_label,
                                    "deviceName": res["deviceName"],
                                    "mode": params.get("mode"),
                                    "width": res["width"],
                                    "height": res["height"],
                                    "metrics": res["metrics"],
                                    "rawJpegB64": raw_b64_inline,
                                    "denoisedJpegB64": dn_b64,
                                }
                            )
                        )
                        m = res["metrics"]
                        print(
                            f"[Agent] Done job {job_id[:8]}: total={m['tEngineTotalMs']}ms "
                            f"(RT={m['tRaytraceMs']}ms, NLM={m['tDenoiseMs']}ms)",
                            flush=True,
                        )
                    except Exception as job_exc:
                        print(f"[Agent] Job {job_id[:8]} failed: {job_exc}", flush=True)
                        try:
                            await ws.send(
                                json.dumps(
                                    {
                                        "type": "job_error",
                                        "jobId": job_id,
                                        "raceId": race_id,
                                        "nodeId": args.node_id,
                                        "error": str(job_exc),
                                    }
                                )
                            )
                        except Exception:
                            pass

                try:
                    async for raw_msg in ws:
                        if not isinstance(raw_msg, str):
                            continue
                        msg = json.loads(raw_msg)
                        mtype = msg.get("type")

                        if mtype == "ping":
                            await ws.send(json.dumps({"type": "pong", "ts": msg.get("ts")}))
                            continue

                        if mtype == "job":
                            t = asyncio.create_task(process_job(msg))
                            active_tasks.add(t)
                            t.add_done_callback(active_tasks.discard)
                finally:
                    for t in list(active_tasks):
                        t.cancel()
        except Exception as exc:
            print(f"[Agent] Disconnected ({exc}). Reconnecting in {backoff:.1f}s...", flush=True)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.5, 4.0)


def resolve_public_dir(override: str | Path | None = None) -> Path:
    if override:
        return Path(override).resolve()
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "public"
        if bundled.exists():
            return bundled.resolve()
    return (Path(__file__).resolve().parent.parent / "worker" / "public").resolve()


def create_offline_server(args: argparse.Namespace) -> ThreadingHTTPServer:
    """Plan B: Build ThreadingHTTPServer serving the exact same web dashboard locally."""
    public_dir = resolve_public_dir(getattr(args, "public_dir", None))
    if not public_dir.exists():
        print(f"[ERROR] Static UI folder not found at {public_dir}")
        sys.exit(1)

    db_lock = threading.Lock()
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute(
        """
        CREATE TABLE benchmark_runs (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            job_type TEXT NOT NULL,
            scene TEXT NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            spp INTEGER NOT NULL,
            max_bounces INTEGER NOT NULL,
            nlm_enabled INTEGER NOT NULL,
            node_id TEXT NOT NULL,
            node_label TEXT NOT NULL,
            mode TEXT NOT NULL,
            t_raytrace_ms REAL NOT NULL,
            t_denoise_ms REAL NOT NULL,
            t_transfer_ms REAL NOT NULL,
            t_encode_ms REAL NOT NULL,
            t_network_ms REAL NOT NULL,
            t_total_ms REAL NOT NULL,
            rays_cast INTEGER NOT NULL
        )
        """
    )

    engine_host = args.engine_host
    engine_port = args.engine_port

    class OfflineHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *a: Any) -> None:
            print(f"[OfflineUI] {fmt % a}", flush=True)

        def _send_json(self, obj: Any, status: int = 200) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/nodes":
                try:
                    info = ping_engine(engine_host, engine_port)
                    caps = info["capabilities"]
                    has_cuda = any(c.startswith("cuda_") for c in caps)
                    nodes = [
                        {
                            "nodeId": "local-offline",
                            "label": f"Modo Offline Local ({info['deviceName']})",
                            "deviceName": info["deviceName"],
                            "capabilities": caps,
                            "hasCuda": has_cuda,
                            "cpuThreads": info["cpuThreads"],
                            "status": "online",
                            "offlineMode": True,
                        }
                    ]
                except Exception:
                    nodes = []
                self._send_json({"nodes": nodes, "offlineMode": True})
                return

            if path == "/api/history":
                with db_lock:
                    rows = db.execute(
                        "SELECT * FROM benchmark_runs ORDER BY created_at DESC LIMIT 100"
                    ).fetchall()
                    cols = [d[0] for d in db.execute("SELECT * FROM benchmark_runs LIMIT 0").description]
                self._send_json({"runs": [dict(zip(cols, r)) for r in rows]})
                return

            # Serve static files from worker/public
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (public_dir / rel).resolve()
            if not str(target).startswith(str(public_dir)) or not target.is_file():
                self.send_error(404, "Not Found")
                return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_DELETE(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/history":
                with db_lock:
                    db.execute("DELETE FROM benchmark_runs")
                    db.commit()
                self._send_json({"ok": True})
                return
            self.send_error(404)

        def _execute_local(self, body: dict[str, Any], mode_override: str | None = None) -> dict[str, Any]:
            job_type = body.get("jobType", "path_trace")
            params = dict(body.get("params", {}))
            info = ping_engine(engine_host, engine_port)
            caps = info["capabilities"]
            failover_used = False
            failover_reason = ""

            if mode_override:
                params["mode"] = mode_override
            elif params.get("mode", "auto") == "auto":
                params["mode"] = "cuda_shared" if "cuda_shared" in caps else "cpu_omp"

            if params["mode"] not in caps:
                orig = params["mode"]
                params["mode"] = "cpu_omp" if "cpu_omp" in caps else "cpu_seq"
                failover_used = True
                failover_reason = f"Modo '{orig}' indisponível offline; executado em {params['mode']}."

            img_b64 = body.get("imageB64", "")
            img_bytes = base64.b64decode(img_b64) if img_b64 else b""
            t0 = time.perf_counter()
            res = run_job_tcp(engine_host, engine_port, job_type, params, img_bytes)
            wall_ms = (time.perf_counter() - t0) * 1000.0
            m = res["metrics"]
            net_ms = max(0.0, round(wall_ms - m["tEngineTotalMs"], 3))
            m["tNetworkMs"] = net_ms
            m["tTotalMs"] = round(wall_ms, 3)

            run_id = str(uuid.uuid4())
            created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with db_lock:
                db.execute(
                    """
                    INSERT INTO benchmark_runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        run_id,
                        created_at,
                        job_type,
                        params.get("scene", "upload" if job_type == "denoise_image" else "cornell"),
                        res["width"],
                        res["height"],
                        int(params.get("spp", 0)),
                        int(params.get("maxBounces", 0)),
                        1 if params.get("nlmEnabled", True) else 0,
                        "local-offline",
                        f"Offline ({res['deviceName']})",
                        params["mode"],
                        m["tRaytraceMs"],
                        m["tDenoiseMs"],
                        m["tTransferMs"],
                        m["tEncodeMs"],
                        net_ms,
                        m["tTotalMs"],
                        m["raysCast"],
                    ),
                )
                db.commit()

            return {
                "jobId": run_id,
                "nodeId": "local-offline",
                "nodeLabel": f"Offline ({res['deviceName']})",
                "deviceName": res["deviceName"],
                "mode": params["mode"],
                "width": res["width"],
                "height": res["height"],
                "metrics": m,
                "rawJpegB64": _encode_b64(res["rawJpeg"]),
                "denoisedJpegB64": _encode_b64(res["denoisedJpeg"]),
                "failoverUsed": failover_used,
                "failoverReason": failover_reason,
            }

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            try:
                body = self._read_json()
                if path == "/api/render":
                    result = self._execute_local(body)
                    self._send_json(result)
                    return
                if path == "/api/render-buckets":
                    params = dict(body.get("params", {}))
                    full_w = int(params.get("width", 640))
                    full_h = int(params.get("height", 360))
                    cols = max(1, min(6, int(body.get("cols", 4))))
                    rows = max(1, min(6, int(body.get("rows", 3))))
                    t0 = time.perf_counter()
                    buckets = []
                    total_rays = 0
                    total_rt = 0.0
                    idx = 0
                    for r in range(rows):
                        y0 = (r * full_h) // rows
                        y1 = ((r + 1) * full_h) // rows
                        for c in range(cols):
                            x0 = (c * full_w) // cols
                            x1 = ((c + 1) * full_w) // cols
                            tp = dict(params, nlmEnabled=False, tileX=x0, tileY=y0, tileW=x1 - x0, tileH=y1 - y0)
                            res = self._execute_local({"jobType": "path_trace", "params": tp})
                            total_rays += res["metrics"]["raysCast"]
                            total_rt += res["metrics"]["tRaytraceMs"]
                            buckets.append({
                                "index": idx, "tileX": x0, "tileY": y0, "tileW": x1 - x0, "tileH": y1 - y0,
                                "nodeId": "local-offline", "nodeLabel": res["nodeLabel"], "hasCuda": False,
                                "mode": res["mode"], "tRaytraceMs": res["metrics"]["tRaytraceMs"],
                                "tTotalMs": res["metrics"]["tTotalMs"], "raysCast": res["metrics"]["raysCast"],
                                "jpegB64": res["rawJpegB64"],
                            })
                            idx += 1
                    wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    self._send_json({
                        "bucketJobId": str(uuid.uuid4()), "width": full_w, "height": full_h,
                        "totalBuckets": len(buckets), "completed": len(buckets), "failed": 0,
                        "wallMs": wall_ms, "totalRays": total_rays,
                        "nodeStats": [{"nodeId": "local-offline", "label": "Offline CPU", "hasCuda": False, "mode": "cpu_omp", "buckets": len(buckets), "raytraceMs": total_rt, "raysCast": total_rays}],
                        "buckets": buckets,
                    })
                    return
                if path == "/api/finalize":
                    img_b64 = body.get("imageB64", "")
                    params = dict(body.get("params", {}))
                    t0 = time.perf_counter()
                    nlm_res = self._execute_local({"jobType": "denoise_image", "params": params, "imageB64": img_b64}) if body.get("nlmEnabled", True) else None
                    bloom_res = self._execute_local({"jobType": "postfx_bloom", "params": params, "imageB64": img_b64}, mode_override="cpu_omp") if body.get("bloomEnabled", False) else None
                    self._send_json({"wallMs": round((time.perf_counter() - t0) * 1000.0, 2), "parallelExecuted": False, "nlm": nlm_res, "bloom": bloom_res})
                    return
                if path == "/api/race":
                    left_mode = body.get("leftMode", "cpu_seq")
                    right_mode = body.get("rightMode", "cpu_omp")
                    left = self._execute_local(body, mode_override=left_mode)
                    right = self._execute_local(body, mode_override=right_mode)
                    self._send_json({"raceId": str(uuid.uuid4()), "results": [left, right]})
                    return
                self.send_error(404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)

    return ThreadingHTTPServer(("127.0.0.1", args.http_port), OfflineHandler)


def run_offline_ui(args: argparse.Namespace) -> None:
    """Plan B: Serve the exact same web dashboard locally with zero internet dependency."""
    server = create_offline_server(args)
    print(f"[OfflineUI] Plan B local dashboard running at http://127.0.0.1:{args.http_port}", flush=True)
    print(f"[OfflineUI] Forwarding jobs via TCP socket to {args.engine_host}:{args.engine_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[OfflineUI] Shutting down.", flush=True)
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="GPUR Compute Node Agent (WSS <-> TCP) & Offline UI")
    parser.add_argument("--worker-url", default="ws://127.0.0.1:8787/ws/node", help="Cloudflare Worker WebSocket URL")
    parser.add_argument("--token", default=os.environ.get("NODE_AUTH_TOKEN", "dev-secret-token"), help="Node auth token")
    parser.add_argument("--node-id", default=f"node-{platform.node().lower()}", help="Unique node ID")
    parser.add_argument("--label", default="", help="Human-readable label shown in dashboard")
    parser.add_argument("--restrict-modes", default="", help="Optional comma-separated mode subset (e.g. cpu_seq,cpu_omp)")
    parser.add_argument("--engine-host", default="127.0.0.1", help="Local C++ TCP engine host")
    parser.add_argument("--engine-port", type=int, default=9000, help="Local C++ TCP engine port")
    parser.add_argument("--offline-ui", action="store_true", help="Run Plan B local HTTP dashboard without Cloudflare")
    parser.add_argument("--http-port", type=int, default=8000, help="HTTP port for --offline-ui")
    args = parser.parse_args()

    if args.offline_ui:
        run_offline_ui(args)
    else:
        try:
            asyncio.run(run_cluster_agent(args))
        except KeyboardInterrupt:
            print("\n[Agent] Stopped.")


if __name__ == "__main__":
    main()
