"""Binary TCP client speaking the GPUR v1 protocol to the C++/OpenMP/CUDA engine."""

from __future__ import annotations

import socket
import struct
from typing import Any

PROTOCOL_MAGIC = 0x47505552  # "GPUR"
PROTOCOL_VERSION = 1

OP_PING = 0
OP_PATH_TRACE = 1
OP_DENOISE_IMAGE = 2
OP_POSTFX_BLOOM = 3

MODE_MAP = {
    "cpu_seq": 0,
    "cpu_omp": 1,
    "cuda_global": 2,
    "cuda_shared": 3,
}

SCENE_MAP = {
    "spheres": 0,
    "cornell": 1,
    "studio": 2,
    "planetary": 3,
    "prism": 4,
    "pyramid": 5,
}

REQ_FMT = "<9I3f3If6I"
RESP_FMT = "<7I6dQ2I64s128s"
REQ_SIZE = struct.calcsize(REQ_FMT)
RESP_SIZE = struct.calcsize(RESP_FMT)


def _recv_all(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError(f"TCP engine closed connection after {len(buf)}/{n} bytes")
        buf.extend(chunk)
    return bytes(buf)


def cap_mask_to_modes(mask: int) -> list[str]:
    modes: list[str] = []
    if mask & (1 << 0):
        modes.append("cpu_seq")
    if mask & (1 << 1):
        modes.append("cpu_omp")
    if mask & (1 << 2):
        modes.append("cuda_global")
    if mask & (1 << 3):
        modes.append("cuda_shared")
    return modes


def _send_request(
    host: str,
    port: int,
    opcode: int,
    params: dict[str, Any] | None = None,
    payload: bytes = b"",
    timeout: float = 300.0,
) -> dict[str, Any]:
    p = params or {}
    mode_val = p.get("mode", "cpu_omp")
    mode_id = MODE_MAP.get(mode_val, int(mode_val) if isinstance(mode_val, int) else 1)

    scene_val = p.get("scene", "cornell")
    scene_id = SCENE_MAP.get(scene_val, int(scene_val) if isinstance(scene_val, int) else 1)

    header = struct.pack(
        REQ_FMT,
        PROTOCOL_MAGIC,
        PROTOCOL_VERSION,
        opcode,
        mode_id,
        scene_id,
        int(p.get("width", 640)),
        int(p.get("height", 360)),
        int(p.get("spp", 32)),
        int(p.get("maxBounces", 5)),
        float(p.get("camYaw", 0.0)),
        float(p.get("camPitch", 6.0)),
        float(p.get("camDist", 4.6)),
        1 if p.get("nlmEnabled", True) else 0,
        int(p.get("nlmPatchRadius", 2)),
        int(p.get("nlmSearchRadius", 6)),
        float(p.get("nlmH", 0.20)),
        int(p.get("seed", 42)),
        len(payload),
        int(p.get("tileX", 0)),
        int(p.get("tileY", 0)),
        int(p.get("tileW", 0)),
        int(p.get("tileH", 0)),
    )

    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.sendall(header)
        if payload:
            sock.sendall(payload)

        raw_resp = _recv_all(sock, RESP_SIZE)
        fields = struct.unpack(RESP_FMT, raw_resp)
        (
            magic,
            version,
            status,
            capabilities,
            cpu_threads,
            width,
            height,
            t_raytrace_ms,
            t_denoise_ms,
            t_h2d_ms,
            t_d2h_ms,
            t_encode_ms,
            t_total_ms,
            rays_cast,
            raw_jpeg_bytes,
            denoised_jpeg_bytes,
            device_name_b,
            error_msg_b,
        ) = fields

        if magic != PROTOCOL_MAGIC or version != PROTOCOL_VERSION:
            raise RuntimeError(f"Invalid engine response magic/version: {magic:#x} v{version}")

        device_name = device_name_b.split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        error_msg = error_msg_b.split(b"\x00", 1)[0].decode("utf-8", errors="replace")

        raw_jpeg = _recv_all(sock, raw_jpeg_bytes) if raw_jpeg_bytes > 0 else b""
        denoised_jpeg = _recv_all(sock, denoised_jpeg_bytes) if denoised_jpeg_bytes > 0 else b""

        if status != 0:
            raise RuntimeError(f"Engine error (status={status}): {error_msg}")

        return {
            "status": status,
            "capabilities": cap_mask_to_modes(capabilities),
            "cpuThreads": cpu_threads,
            "deviceName": device_name,
            "width": width,
            "height": height,
            "metrics": {
                "tRaytraceMs": round(t_raytrace_ms, 3),
                "tDenoiseMs": round(t_denoise_ms, 3),
                "tH2dMs": round(t_h2d_ms, 3),
                "tD2hMs": round(t_d2h_ms, 3),
                "tTransferMs": round(t_h2d_ms + t_d2h_ms, 3),
                "tEncodeMs": round(t_encode_ms, 3),
                "tEngineTotalMs": round(t_total_ms, 3),
                "raysCast": rays_cast,
            },
            "rawJpeg": raw_jpeg,
            "denoisedJpeg": denoised_jpeg,
        }


def ping_engine(host: str = "127.0.0.1", port: int = 9000) -> dict[str, Any]:
    return _send_request(host, port, OP_PING, timeout=10.0)


def run_job_tcp(
    host: str,
    port: int,
    job_type: str,
    params: dict[str, Any],
    image_bytes: bytes = b"",
) -> dict[str, Any]:
    if job_type == "denoise_image":
        opcode = OP_DENOISE_IMAGE
    elif job_type == "postfx_bloom":
        opcode = OP_POSTFX_BLOOM
    else:
        opcode = OP_PATH_TRACE
    return _send_request(host, port, opcode, params=params, payload=image_bytes, timeout=300.0)
