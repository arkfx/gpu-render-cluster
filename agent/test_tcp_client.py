"""Integration test for the C++ TCP Socket server using the binary GPUR protocol."""

from __future__ import annotations

import sys
from tcp_client import ping_engine, run_job_tcp


def main() -> int:
    host = "127.0.0.1"
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000

    print(f"[TEST] 1. OP_PING -> {host}:{port}")
    ping = ping_engine(host, port)
    print(f"       Device: {ping['deviceName']} | Caps: {ping['capabilities']} | Threads: {ping['cpuThreads']}")
    assert "cpu_seq" in ping["capabilities"], "Expected cpu_seq capability"

    print("[TEST] 2. OP_PATH_TRACE (Cornell Box, 240x135, 12 SPP, NLM ON, cpu_omp)")
    res_pt = run_job_tcp(
        host,
        port,
        "path_trace",
        {
            "mode": "cpu_omp",
            "scene": "cornell",
            "width": 240,
            "height": 135,
            "spp": 12,
            "maxBounces": 4,
            "camYaw": 0.0,
            "camPitch": 5.0,
            "camDist": 4.6,
            "nlmEnabled": True,
            "nlmPatchRadius": 1,
            "nlmSearchRadius": 4,
            "nlmH": 0.12,
            "seed": 42,
        },
    )
    assert res_pt["rawJpeg"].startswith(b"\xff\xd8\xff"), "Invalid raw JPEG header"
    assert res_pt["denoisedJpeg"].startswith(b"\xff\xd8\xff"), "Invalid denoised JPEG header"
    assert res_pt["metrics"]["raysCast"] > 0, "Expected raysCast > 0"
    print(
        f"       OK! RT={res_pt['metrics']['tRaytraceMs']}ms, NLM={res_pt['metrics']['tDenoiseMs']}ms, "
        f"Raw={len(res_pt['rawJpeg'])}B, Denoised={len(res_pt['denoisedJpeg'])}B"
    )

    print("[TEST] 3. OP_DENOISE_IMAGE (sending raw JPEG back to TCP server for NLM-only)")
    res_img = run_job_tcp(
        host,
        port,
        "denoise_image",
        {
            "mode": "cpu_omp",
            "nlmEnabled": True,
            "nlmPatchRadius": 1,
            "nlmSearchRadius": 4,
            "nlmH": 0.14,
        },
        image_bytes=res_pt["rawJpeg"],
    )
    assert res_img["denoisedJpeg"].startswith(b"\xff\xd8\xff"), "Invalid denoised image JPEG"
    assert res_img["width"] == 240 and res_img["height"] == 135
    print(
        f"       OK! {res_img['width']}x{res_img['height']}, NLM={res_img['metrics']['tDenoiseMs']}ms, "
        f"Out={len(res_img['denoisedJpeg'])}B"
    )

    print("=== ALL TCP INTEGRATION TESTS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
