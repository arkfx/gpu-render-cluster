"""End-to-end cluster verification test against live wrangler dev + C++ TCP engine + 2 agents."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

WORKER_BASE = "http://127.0.0.1:8787"
WORKER_WS = "ws://127.0.0.1:8787/ws/node"
TOKEN = "dev-secret-token"


def http_json(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{WORKER_BASE}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            return err.code, json.loads(raw)
        except Exception:
            return err.code, {"raw": raw}


def wait_for_worker(timeout: float = 20.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            status, _ = http_json("GET", "/api/nodes")
            if status == 200:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("wrangler dev did not become ready in time")


def wait_for_nodes(expected_ids: set[str], timeout: float = 15.0) -> list[dict]:
    t0 = time.time()
    while time.time() - t0 < timeout:
        status, data = http_json("GET", "/api/nodes")
        if status == 200:
            ids = {n["nodeId"] for n in data.get("nodes", [])}
            if expected_ids.issubset(ids):
                return data["nodes"]
        time.sleep(0.3)
    raise RuntimeError(f"Nodes {expected_ids} did not register in time")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    engine_exe = root / "engine" / ("engine_cpu.exe" if sys.platform == "win32" else "engine_cpu")
    agent_py = root / "agent" / "node_agent.py"

    procs: list[subprocess.Popen] = []
    try:
        print("[E2E] 1. Checking wrangler dev readiness & static dashboard...")
        wait_for_worker()
        with urllib.request.urlopen(f"{WORKER_BASE}/", timeout=10) as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200 and "GPUR Cluster" in html, "Dashboard HTML missing"
        print("      OK! Static dashboard served (HTTP 200)")

        print("[E2E] 2. Testing invalid NODE_AUTH_TOKEN rejection (expect HTTP 401)...")
        status, _ = http_json("GET", "/ws/node?token=wrong-token&nodeId=intruder")
        assert status == 401, f"Expected 401 for wrong token, got {status}"
        print("      OK! Rejected unauthorized node with HTTP 401")

        print("[E2E] 3. Launching C++ TCP Engine (port 9020) + 2 Compute Agents...")
        eng = subprocess.Popen([str(engine_exe), "--port", "9020"])
        procs.append(eng)
        time.sleep(0.6)

        agent_seq = subprocess.Popen(
            [
                sys.executable, str(agent_py),
                "--worker-url", WORKER_WS,
                "--token", TOKEN,
                "--node-id", "test-node-seq",
                "--label", "Node Seq (1 thread)",
                "--restrict-modes", "cpu_seq",
                "--engine-port", "9020",
            ]
        )
        procs.append(agent_seq)

        agent_omp = subprocess.Popen(
            [
                sys.executable, str(agent_py),
                "--worker-url", WORKER_WS,
                "--token", TOKEN,
                "--node-id", "test-node-omp",
                "--label", "Node OpenMP (Multi-core)",
                "--restrict-modes", "cpu_omp",
                "--engine-port", "9020",
            ]
        )
        procs.append(agent_omp)

        nodes = wait_for_nodes({"test-node-seq", "test-node-omp"})
        print(f"      OK! Registered nodes: {[n['nodeId'] for n in nodes]}")

        http_json("DELETE", "/api/history")

        print("[E2E] 4. Running POST /api/render (Path Tracing + NLM, Cornell Box)...")
        st, r1 = http_json(
            "POST",
            "/api/render",
            {
                "jobType": "path_trace",
                "params": {
                    "mode": "cpu_omp",
                    "scene": "cornell",
                    "width": 240,
                    "height": 135,
                    "spp": 12,
                    "maxBounces": 4,
                    "nlmEnabled": True,
                    "nlmPatchRadius": 1,
                    "nlmSearchRadius": 4,
                    "nlmH": 0.12,
                },
            },
        )
        assert st == 200, f"Render failed: {st} {r1}"
        raw_bytes = base64.b64decode(r1["rawJpegB64"])
        dn_bytes = base64.b64decode(r1["denoisedJpegB64"])
        assert raw_bytes.startswith(b"\xff\xd8\xff") and dn_bytes.startswith(b"\xff\xd8\xff")
        print(
            f"      OK! node={r1['nodeId']} mode={r1['mode']} "
            f"RT={r1['metrics']['tRaytraceMs']}ms NLM={r1['metrics']['tDenoiseMs']}ms "
            f"Net={r1['metrics']['tNetworkMs']}ms Total={r1['metrics']['tTotalMs']}ms"
        )

        print("[E2E] 5. Running POST /api/race (Node Seq vs Node OpenMP simultaneously)...")
        st, race = http_json(
            "POST",
            "/api/race",
            {
                "jobType": "path_trace",
                "leftNodeId": "test-node-seq",
                "leftMode": "cpu_seq",
                "rightNodeId": "test-node-omp",
                "rightMode": "cpu_omp",
                "params": {
                    "scene": "spheres",
                    "width": 240,
                    "height": 135,
                    "spp": 12,
                    "maxBounces": 4,
                    "nlmEnabled": True,
                    "nlmPatchRadius": 1,
                    "nlmSearchRadius": 4,
                    "nlmH": 0.12,
                },
            },
        )
        assert st == 200 and len(race["results"]) == 2, f"Race failed: {st} {race}"
        assert race["results"][0]["ok"] and race["results"][1]["ok"]
        t_seq = race["results"][0]["metrics"]["tEngineTotalMs"]
        t_omp = race["results"][1]["metrics"]["tEngineTotalMs"]
        print(f"      OK! Race complete: cpu_seq={t_seq:.1f}ms vs cpu_omp={t_omp:.1f}ms (speedup={t_seq/max(0.1,t_omp):.2f}x)")

        print("[E2E] 6. Running POST /api/render (Upload Image -> NLM Denoiser only)...")
        st, r_img = http_json(
            "POST",
            "/api/render",
            {
                "jobType": "denoise_image",
                "params": {
                    "mode": "cpu_omp",
                    "nlmEnabled": True,
                    "nlmPatchRadius": 1,
                    "nlmSearchRadius": 4,
                    "nlmH": 0.14,
                },
                "imageB64": r1["rawJpegB64"],
            },
        )
        assert st == 200 and base64.b64decode(r_img["denoisedJpegB64"]).startswith(b"\xff\xd8\xff")
        print(f"      OK! Image NLM done in {r_img['metrics']['tDenoiseMs']}ms ({r_img['width']}x{r_img['height']})")

        print("[E2E] 7. Testing Auto-Failover (killing OpenMP node, requesting cpu_omp -> expect failover to cpu_seq)...")
        agent_omp.terminate()
        agent_omp.wait(timeout=5)
        time.sleep(0.8)

        st, r_fo = http_json(
            "POST",
            "/api/render",
            {
                "jobType": "path_trace",
                "params": {
                    "mode": "cpu_omp",
                    "scene": "studio",
                    "width": 160,
                    "height": 90,
                    "spp": 8,
                    "maxBounces": 4,
                    "nlmEnabled": True,
                    "nlmPatchRadius": 1,
                    "nlmSearchRadius": 3,
                    "nlmH": 0.12,
                },
            },
        )
        assert st == 200, f"Failover render failed: {st} {r_fo}"
        assert r_fo["failoverUsed"] is True and r_fo["nodeId"] == "test-node-seq"
        print(f"      OK! Failover triggered cleanly -> {r_fo['failoverReason']}")

        print("[E2E] 8. Verifying SQLite Durable Object benchmark history persistence...")
        st, hist = http_json("GET", "/api/history")
        assert st == 200 and len(hist["runs"]) >= 5, f"Expected >=5 saved runs, got {len(hist.get('runs', []))}"
        print(f"      OK! {len(hist['runs'])} benchmark runs persisted in Durable Object SQLite")

        print("=== ALL END-TO-END CLUSTER TESTS PASSED ===")
        return 0
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


if __name__ == "__main__":
    raise SystemExit(main())
