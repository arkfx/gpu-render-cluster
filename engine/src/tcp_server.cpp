#include "pipeline.h"
#include "protocol.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
using SocketFd = SOCKET;
static constexpr SocketFd INVALID_SOCK = INVALID_SOCKET;
static void close_socket(SocketFd s) { closesocket(s); }
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>
using SocketFd = int;
static constexpr SocketFd INVALID_SOCK = -1;
static void close_socket(SocketFd s) { close(s); }
#endif

namespace {

bool recv_all(SocketFd sock, void* buf, size_t len) {
    auto* ptr = static_cast<char*>(buf);
    size_t got = 0;
    while (got < len) {
#ifdef _WIN32
        int n = recv(sock, ptr + got, static_cast<int>(len - got), 0);
#else
        ssize_t n = recv(sock, ptr + got, len - got, 0);
#endif
        if (n <= 0) return false;
        got += static_cast<size_t>(n);
    }
    return true;
}

bool send_all(SocketFd sock, const void* buf, size_t len) {
    const auto* ptr = static_cast<const char*>(buf);
    size_t sent = 0;
    while (sent < len) {
#ifdef _WIN32
        int n = send(sock, ptr + sent, static_cast<int>(len - sent), 0);
#else
        ssize_t n = send(sock, ptr + sent, len - sent, 0);
#endif
        if (n <= 0) return false;
        sent += static_cast<size_t>(n);
    }
    return true;
}

std::mutex g_engine_mutex;

void handle_client(SocketFd client_sock) {
    int nodelay = 1;
    setsockopt(client_sock, IPPROTO_TCP, TCP_NODELAY,
               reinterpret_cast<const char*>(&nodelay), sizeof(nodelay));

    while (true) {
        gpur::JobRequestHeader req{};
        if (!recv_all(client_sock, &req, sizeof(req))) {
            break; // client disconnected cleanly
        }

        gpur::JobResponseHeader resp{};
        resp.magic        = gpur::PROTOCOL_MAGIC;
        resp.version      = gpur::PROTOCOL_VERSION;
        resp.capabilities = gpur::get_capabilities_mask();
        resp.cpu_threads  = gpur::get_cpu_thread_count();

        if (req.magic != gpur::PROTOCOL_MAGIC || req.version != gpur::PROTOCOL_VERSION) {
            resp.status = 1;
            std::snprintf(resp.error_msg, sizeof(resp.error_msg), "Invalid protocol magic/version");
            send_all(client_sock, &resp, sizeof(resp));
            break;
        }

        if (req.payload_bytes > 16u * 1024u * 1024u) {
            resp.status = 2;
            std::snprintf(resp.error_msg, sizeof(resp.error_msg), "Payload exceeds 16 MiB limit");
            send_all(client_sock, &resp, sizeof(resp));
            break;
        }

        std::vector<uint8_t> payload(req.payload_bytes);
        if (req.payload_bytes > 0 && !recv_all(client_sock, payload.data(), req.payload_bytes)) {
            break;
        }

        if (req.opcode == gpur::OP_PING) {
            resp.status = 0;
            std::string gpu_name;
            if (gpur::is_cuda_available(gpu_name)) {
                std::snprintf(resp.device_name, sizeof(resp.device_name), "%s", gpu_name.c_str());
            } else {
                std::snprintf(resp.device_name, sizeof(resp.device_name), "CPU OpenMP (%u threads)", resp.cpu_threads);
            }
            if (!send_all(client_sock, &resp, sizeof(resp))) break;
            continue;
        }

        gpur::PipelineResult res;
        {
            std::lock_guard<std::mutex> lock(g_engine_mutex);
            if (req.mode == gpur::MODE_CUDA_GLOBAL || req.mode == gpur::MODE_CUDA_SHARED) {
                res = gpur::run_pipeline_cuda(req, payload, false);
            } else {
                res = gpur::run_pipeline_cpu(req, payload, false);
            }
        }

        if (!res.ok) {
            resp.status = 3;
            std::snprintf(resp.error_msg, sizeof(resp.error_msg), "%s", res.error_msg.c_str());
            if (!send_all(client_sock, &resp, sizeof(resp))) break;
            continue;
        }

        resp.status              = 0;
        resp.width               = res.width;
        resp.height              = res.height;
        resp.t_raytrace_ms       = res.t_raytrace_ms;
        resp.t_denoise_ms        = res.t_denoise_ms;
        resp.t_h2d_ms            = res.t_h2d_ms;
        resp.t_d2h_ms            = res.t_d2h_ms;
        resp.t_encode_ms         = res.t_encode_ms;
        resp.t_total_ms          = res.t_total_ms;
        resp.rays_cast           = res.rays_cast;
        resp.raw_jpeg_bytes      = static_cast<uint32_t>(res.raw_jpeg.size());
        resp.denoised_jpeg_bytes = static_cast<uint32_t>(res.denoised_jpeg.size());
        std::snprintf(resp.device_name, sizeof(resp.device_name), "%s", res.device_name.c_str());

        if (!send_all(client_sock, &resp, sizeof(resp))) break;
        if (!res.raw_jpeg.empty() && !send_all(client_sock, res.raw_jpeg.data(), res.raw_jpeg.size())) break;
        if (!res.denoised_jpeg.empty() && !send_all(client_sock, res.denoised_jpeg.data(), res.denoised_jpeg.size())) break;
    }

    close_socket(client_sock);
}

double compute_mae(const std::vector<gpur::FloatRGB>& a, const std::vector<gpur::FloatRGB>& b) {
    if (a.size() != b.size() || a.empty()) return 1e9;
    double sum = 0.0;
    for (size_t i = 0; i < a.size(); ++i) {
        sum += std::fabs(a[i].r - b[i].r) + std::fabs(a[i].g - b[i].g) + std::fabs(a[i].b - b[i].b);
    }
    return sum / (static_cast<double>(a.size()) * 3.0);
}

int run_self_test() {
    std::cout << "=== GPU Render Cluster Engine Self-Test ===" << std::endl;
    std::string gpu_name;
    bool has_cuda = gpur::is_cuda_available(gpu_name);
    std::cout << "CPU Threads (OpenMP): " << gpur::get_cpu_thread_count() << std::endl;
    std::cout << "CUDA Available: " << (has_cuda ? gpu_name : "NO (CPU-only build)") << std::endl;

    gpur::JobRequestHeader req{};
    req.magic             = gpur::PROTOCOL_MAGIC;
    req.version           = gpur::PROTOCOL_VERSION;
    req.opcode            = gpur::OP_PATH_TRACE;
    req.scene_id          = gpur::SCENE_CORNELL;
    req.width             = 160;
    req.height            = 90;
    req.spp               = 8;
    req.max_bounces       = 4;
    req.cam_yaw           = 0.0f;
    req.cam_pitch         = 4.0f;
    req.cam_dist          = 4.6f;
    req.nlm_enabled       = 1;
    req.nlm_patch_radius  = 1;
    req.nlm_search_radius = 4;
    req.nlm_h             = 0.12f;
    req.seed              = 12345;

    std::vector<uint8_t> empty_payload;

    req.mode = gpur::MODE_CPU_SEQ;
    auto r_seq = gpur::run_pipeline_cpu(req, empty_payload, true);
    if (!r_seq.ok) {
        std::cerr << "[FAIL] CPU_SEQ: " << r_seq.error_msg << std::endl;
        return 1;
    }
    std::cout << "[OK] CPU_SEQ  : RT=" << r_seq.t_raytrace_ms << "ms, NLM=" << r_seq.t_denoise_ms
              << "ms, RawJPG=" << r_seq.raw_jpeg.size() << "B, DenoisedJPG=" << r_seq.denoised_jpeg.size() << "B" << std::endl;

    req.mode = gpur::MODE_CPU_OMP;
    auto r_omp = gpur::run_pipeline_cpu(req, empty_payload, true);
    if (!r_omp.ok) {
        std::cerr << "[FAIL] CPU_OMP: " << r_omp.error_msg << std::endl;
        return 1;
    }
    double mae_omp_raw = compute_mae(r_seq.raw_floats, r_omp.raw_floats);
    double mae_omp_dn  = compute_mae(r_seq.denoised_floats, r_omp.denoised_floats);
    std::cout << "[OK] CPU_OMP  : RT=" << r_omp.t_raytrace_ms << "ms, NLM=" << r_omp.t_denoise_ms
              << "ms, MAE_raw=" << mae_omp_raw << ", MAE_nlm=" << mae_omp_dn << std::endl;
    if (mae_omp_raw > 1e-4 || mae_omp_dn > 1e-4) {
        std::cerr << "[FAIL] Numerical mismatch between CPU_SEQ and CPU_OMP!" << std::endl;
        return 1;
    }

    // Verify OP_DENOISE_IMAGE round-trip using raw JPEG from above
    gpur::JobRequestHeader dn_req = req;
    dn_req.opcode = gpur::OP_DENOISE_IMAGE;
    dn_req.mode   = gpur::MODE_CPU_OMP;
    dn_req.payload_bytes = static_cast<uint32_t>(r_omp.raw_jpeg.size());
    auto r_img_dn = gpur::run_pipeline_cpu(dn_req, r_omp.raw_jpeg, false);
    if (!r_img_dn.ok || r_img_dn.denoised_jpeg.empty()) {
        std::cerr << "[FAIL] OP_DENOISE_IMAGE: " << r_img_dn.error_msg << std::endl;
        return 1;
    }
    std::cout << "[OK] IMG_NLM  : " << r_img_dn.width << "x" << r_img_dn.height
              << ", NLM=" << r_img_dn.t_denoise_ms << "ms, OutJPG=" << r_img_dn.denoised_jpeg.size() << "B" << std::endl;

    // Verify all 6 scenes render cleanly
    for (uint32_t sc = 0; sc <= 5; ++sc) {
        req.scene_id = sc;
        req.mode = gpur::MODE_CPU_OMP;
        req.nlm_enabled = 0;
        auto rs = gpur::run_pipeline_cpu(req, empty_payload, false);
        if (!rs.ok || rs.raw_jpeg.empty()) {
            std::cerr << "[FAIL] Scene " << sc << ": " << rs.error_msg << std::endl;
            return 1;
        }
        std::cout << "[OK] Scene " << sc << "  : RT=" << rs.t_raytrace_ms << "ms, Rays=" << rs.rays_cast << std::endl;
    }

    // Verify bucket/tile rendering matches full-frame coordinates
    {
        gpur::JobRequestHeader treq = req;
        treq.scene_id = gpur::SCENE_CORNELL;
        treq.mode = gpur::MODE_CPU_OMP;
        treq.nlm_enabled = 0;
        treq.tile_x = 40; treq.tile_y = 20; treq.tile_w = 80; treq.tile_h = 45;
        auto rt = gpur::run_pipeline_cpu(treq, empty_payload, false);
        if (!rt.ok || rt.width != 80 || rt.height != 45 || rt.raw_jpeg.empty()) {
            std::cerr << "[FAIL] Bucket tile render: " << rt.error_msg << std::endl;
            return 1;
        }
        std::cout << "[OK] BUCKET   : 80x45 tile RT=" << rt.t_raytrace_ms << "ms, JPG=" << rt.raw_jpeg.size() << "B" << std::endl;
    }

    // Verify OP_POSTFX_BLOOM (CPU OpenMP Cinematic Bloom)
    {
        gpur::JobRequestHeader fx_req = req;
        fx_req.opcode = gpur::OP_POSTFX_BLOOM;
        fx_req.mode   = gpur::MODE_CPU_OMP;
        fx_req.nlm_h  = 0.22f;
        fx_req.payload_bytes = static_cast<uint32_t>(r_omp.raw_jpeg.size());
        auto rfx = gpur::run_pipeline_cpu(fx_req, r_omp.raw_jpeg, false);
        if (!rfx.ok || rfx.raw_jpeg.empty() || rfx.denoised_jpeg.empty()) {
            std::cerr << "[FAIL] OP_POSTFX_BLOOM: " << rfx.error_msg << std::endl;
            return 1;
        }
        std::cout << "[OK] BLOOM_FX : " << rfx.width << "x" << rfx.height
                  << ", FX=" << rfx.t_denoise_ms << "ms, GlowJPG=" << rfx.raw_jpeg.size()
                  << "B, FinalJPG=" << rfx.denoised_jpeg.size() << "B" << std::endl;
    }

    if (has_cuda) {
        req.scene_id = gpur::SCENE_CORNELL;
        req.nlm_enabled = 1;

        req.mode = gpur::MODE_CUDA_GLOBAL;
        auto r_cg = gpur::run_pipeline_cuda(req, empty_payload, true);
        if (!r_cg.ok) {
            std::cerr << "[FAIL] CUDA_GLOBAL: " << r_cg.error_msg << std::endl;
            return 1;
        }
        double mae_cg_raw = compute_mae(r_seq.raw_floats, r_cg.raw_floats);
        double mae_cg_dn  = compute_mae(r_seq.denoised_floats, r_cg.denoised_floats);
        std::cout << "[OK] CUDA_GLB : RT=" << r_cg.t_raytrace_ms << "ms, NLM=" << r_cg.t_denoise_ms
                  << "ms, H2D=" << r_cg.t_h2d_ms << "ms, D2H=" << r_cg.t_d2h_ms
                  << "ms, MAE_raw=" << mae_cg_raw << ", MAE_nlm=" << mae_cg_dn << std::endl;

        req.mode = gpur::MODE_CUDA_SHARED;
        auto r_cs = gpur::run_pipeline_cuda(req, empty_payload, true);
        if (!r_cs.ok) {
            std::cerr << "[FAIL] CUDA_SHARED: " << r_cs.error_msg << std::endl;
            return 1;
        }
        double mae_cs_dn = compute_mae(r_cg.denoised_floats, r_cs.denoised_floats);
        std::cout << "[OK] CUDA_SHM : RT=" << r_cs.t_raytrace_ms << "ms, NLM=" << r_cs.t_denoise_ms
                  << "ms, MAE(Global vs Shared)=" << mae_cs_dn << std::endl;
        if (mae_cg_raw > 5e-3 || mae_cs_dn > 1e-4) {
            std::cerr << "[FAIL] CUDA numerical mismatch!" << std::endl;
            return 1;
        }
    }

    std::cout << "=== ALL SELF-TESTS PASSED ===" << std::endl;
    return 0;
}

int run_benchmark() {
    std::string gpu_name;
    bool has_cuda = gpur::is_cuda_available(gpu_name);
    std::cout << "mode,scene,width,height,spp,patch_r,search_r,t_raytrace_ms,t_denoise_ms,t_h2d_ms,t_d2h_ms,t_total_ms,rays_cast\n";

    struct BenchCase { uint32_t w, h, spp; };
    BenchCase cases[] = {
        {480, 270, 16},
        {640, 360, 32},
        {960, 540, 64},
        {1280, 720, 64}
    };

    std::vector<uint32_t> modes = {gpur::MODE_CPU_SEQ, gpur::MODE_CPU_OMP};
    if (has_cuda) {
        modes.push_back(gpur::MODE_CUDA_GLOBAL);
        modes.push_back(gpur::MODE_CUDA_SHARED);
    }

    const char* mode_names[] = {"cpu_seq", "cpu_omp", "cuda_global", "cuda_shared"};
    std::vector<uint8_t> empty_payload;

    for (const auto& bc : cases) {
        for (uint32_t m : modes) {
            // Skip very slow CPU_SEQ on 720p@64SPP only if desired? No, let user see real numbers or cap at 960x540
            gpur::JobRequestHeader req{};
            req.magic             = gpur::PROTOCOL_MAGIC;
            req.version           = gpur::PROTOCOL_VERSION;
            req.opcode            = gpur::OP_PATH_TRACE;
            req.mode              = m;
            req.scene_id          = gpur::SCENE_CORNELL;
            req.width             = bc.w;
            req.height            = bc.h;
            req.spp               = bc.spp;
            req.max_bounces       = 5;
            req.cam_yaw           = 0.0f;
            req.cam_pitch         = 4.0f;
            req.cam_dist          = 4.6f;
            req.nlm_enabled       = 1;
            req.nlm_patch_radius  = 2;
            req.nlm_search_radius = 6;
            req.nlm_h             = 0.12f;
            req.seed              = 777;

            auto res = (m >= gpur::MODE_CUDA_GLOBAL)
                ? gpur::run_pipeline_cuda(req, empty_payload, false)
                : gpur::run_pipeline_cpu(req, empty_payload, false);

            if (res.ok) {
                std::cout << mode_names[m] << ",cornell," << bc.w << "," << bc.h << "," << bc.spp
                          << ",2,6," << res.t_raytrace_ms << "," << res.t_denoise_ms << ","
                          << res.t_h2d_ms << "," << res.t_d2h_ms << "," << res.t_total_ms << ","
                          << res.rays_cast << std::endl;
            }
        }
    }
    return 0;
}

} // namespace

int main(int argc, char** argv) {
    int port = 9000;
    std::string bind_host = "127.0.0.1";

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--self-test") {
            return run_self_test();
        } else if (arg == "--benchmark") {
            return run_benchmark();
        } else if (arg == "--port" && i + 1 < argc) {
            port = std::atoi(argv[++i]);
        } else if (arg == "--host" && i + 1 < argc) {
            bind_host = argv[++i];
        }
    }

#ifdef _WIN32
    WSADATA wsaData;
    if (WSAStartup(MAKEWORD(2, 2), &wsaData) != 0) {
        std::cerr << "WSAStartup failed" << std::endl;
        return 1;
    }
#endif

    SocketFd server_sock = socket(AF_INET, SOCK_STREAM, 0);
    if (server_sock == INVALID_SOCK) {
        std::cerr << "Failed to create TCP socket" << std::endl;
        return 1;
    }

    int opt = 1;
    setsockopt(server_sock, SOL_SOCKET, SO_REUSEADDR, reinterpret_cast<const char*>(&opt), sizeof(opt));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port   = htons(static_cast<uint16_t>(port));
    inet_pton(AF_INET, bind_host.c_str(), &addr.sin_addr);

    if (bind(server_sock, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        std::cerr << "Failed to bind TCP socket on " << bind_host << ":" << port << std::endl;
        close_socket(server_sock);
        return 1;
    }

    if (listen(server_sock, 16) != 0) {
        std::cerr << "Failed to listen on TCP socket" << std::endl;
        close_socket(server_sock);
        return 1;
    }

    std::string gpu_name;
    bool has_cuda = gpur::is_cuda_available(gpu_name);
    std::cout << "[GPUR Engine] TCP server listening on " << bind_host << ":" << port
              << " | OpenMP threads=" << gpur::get_cpu_thread_count()
              << " | CUDA=" << (has_cuda ? gpu_name : "OFF") << std::endl;

    while (true) {
        sockaddr_in client_addr{};
#ifdef _WIN32
        int client_len = sizeof(client_addr);
#else
        socklen_t client_len = sizeof(client_addr);
#endif
        SocketFd client_sock = accept(server_sock, reinterpret_cast<sockaddr*>(&client_addr), &client_len);
        if (client_sock == INVALID_SOCK) continue;
        std::thread(handle_client, client_sock).detach();
    }

    close_socket(server_sock);
#ifdef _WIN32
    WSACleanup();
#endif
    return 0;
}
