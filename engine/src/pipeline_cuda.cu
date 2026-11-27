#include "pipeline.h"
#include "math_scene.h"

#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <string>
#include <vector>

namespace gpur {

using Clock = std::chrono::steady_clock;

static double ms_since(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

__constant__ SceneData c_scene;

static constexpr int BLOCK_DIM = 16;

__global__ void pathtrace_kernel(float4* out_raw, unsigned long long* out_rays,
                                 int full_w, int full_h,
                                 int tile_x, int tile_y, int tile_w, int tile_h,
                                 uint32_t spp, uint32_t max_bounces, uint32_t seed) {
    int lx = blockIdx.x * blockDim.x + threadIdx.x;
    int ly = blockIdx.y * blockDim.y + threadIdx.y;
    if (lx >= tile_w || ly >= tile_h) return;

    int x = tile_x + lx;
    int y = tile_y + ly;

    Pcg32 rng;
    uint64_t pix_idx = static_cast<uint64_t>(y) * full_w + static_cast<uint64_t>(x);
    rng.init(pix_idx ^ (static_cast<uint64_t>(seed) * 0x9E3779B97F4A7C15ULL), pix_idx + 17ULL);

    Vec3 col(0.0f, 0.0f, 0.0f);
    uint32_t pix_rays = 0;

    for (uint32_t s = 0; s < spp; ++s) {
        float u = (static_cast<float>(x) + rng.next_f()) / static_cast<float>(full_w);
        float v = (static_cast<float>(full_h - 1 - y) + rng.next_f()) / static_cast<float>(full_h);
        Vec3 dir = c_scene.cam.lower_left + c_scene.cam.horizontal * u + c_scene.cam.vertical * v - c_scene.cam.origin;
        Ray ray(c_scene.cam.origin, normalize3(dir));
        col += trace_path(ray, c_scene, static_cast<int>(max_bounces), rng, pix_rays);
    }

    col = col / static_cast<float>(spp);
    Vec3 mapped = tonemap_gamma(col);
    out_raw[ly * tile_w + lx] = make_float4(mapped.x, mapped.y, mapped.z, 1.0f);
    atomicAdd(out_rays, static_cast<unsigned long long>(pix_rays));
}

__global__ void nlm_global_kernel(const float4* __restrict__ input, float4* __restrict__ output,
                                  int w, int h, int patch_r, int search_r, float inv_h2) {
    int x = blockIdx.x * blockDim.x + threadIdx.x;
    int y = blockIdx.y * blockDim.y + threadIdx.y;
    if (x >= w || y >= h) return;

    float sum_r = 0.0f, sum_g = 0.0f, sum_b = 0.0f;
    float sum_w = 0.0f;
    float max_w = 0.0f;

    for (int dy = -search_r; dy <= search_r; ++dy) {
        int ny = min(max(y + dy, 0), h - 1);
        for (int dx = -search_r; dx <= search_r; ++dx) {
            if (dx == 0 && dy == 0) continue;
            int nx = min(max(x + dx, 0), w - 1);

            float dist2 = 0.0f;
            for (int py = -patch_r; py <= patch_r; ++py) {
                int ay = min(max(y + py, 0), h - 1);
                int by = min(max(y + dy + py, 0), h - 1);
                for (int px = -patch_r; px <= patch_r; ++px) {
                    int ax = min(max(x + px, 0), w - 1);
                    int bx = min(max(x + dx + px, 0), w - 1);
                    float4 a = input[ay * w + ax];
                    float4 b = input[by * w + bx];
                    float dr = a.x - b.x;
                    float dg = a.y - b.y;
                    float db = a.z - b.z;
                    dist2 += dr * dr + dg * dg + db * db;
                }
            }

            float weight = expf(-dist2 * inv_h2);
            if (weight > max_w) max_w = weight;
            float4 q = input[ny * w + nx];
            sum_r += weight * q.x;
            sum_g += weight * q.y;
            sum_b += weight * q.z;
            sum_w += weight;
        }
    }

    float center_w = fmaxf(max_w, 1e-4f);
    float4 c = input[y * w + x];
    sum_r += center_w * c.x;
    sum_g += center_w * c.y;
    sum_b += center_w * c.z;
    sum_w += center_w;

    float inv_w = (sum_w > 1e-8f) ? (1.0f / sum_w) : 1.0f;
    output[y * w + x] = make_float4(
        clamp01(sum_r * inv_w),
        clamp01(sum_g * inv_w),
        clamp01(sum_b * inv_w),
        1.0f
    );
}

__global__ void nlm_shared_kernel(const float4* __restrict__ input, float4* __restrict__ output,
                                  int w, int h, int patch_r, int search_r, float inv_h2) {
    extern __shared__ float4 s_tile[];

    const int halo = search_r + patch_r;
    const int tile_dim = BLOCK_DIM + 2 * halo;
    const int block_origin_x = static_cast<int>(blockIdx.x) * BLOCK_DIM - halo;
    const int block_origin_y = static_cast<int>(blockIdx.y) * BLOCK_DIM - halo;

    const int tid = static_cast<int>(threadIdx.y) * BLOCK_DIM + static_cast<int>(threadIdx.x);
    const int total_elems = tile_dim * tile_dim;

    for (int idx = tid; idx < total_elems; idx += BLOCK_DIM * BLOCK_DIM) {
        int ty = idx / tile_dim;
        int tx = idx % tile_dim;
        int gx = min(max(block_origin_x + tx, 0), w - 1);
        int gy = min(max(block_origin_y + ty, 0), h - 1);
        s_tile[idx] = input[gy * w + gx];
    }
    __syncthreads();

    int x = static_cast<int>(blockIdx.x) * BLOCK_DIM + static_cast<int>(threadIdx.x);
    int y = static_cast<int>(blockIdx.y) * BLOCK_DIM + static_cast<int>(threadIdx.y);
    if (x >= w || y >= h) return;

    const int lx = static_cast<int>(threadIdx.x) + halo;
    const int ly = static_cast<int>(threadIdx.y) + halo;

    float sum_r = 0.0f, sum_g = 0.0f, sum_b = 0.0f;
    float sum_w = 0.0f;
    float max_w = 0.0f;

    for (int dy = -search_r; dy <= search_r; ++dy) {
        int ny = ly + dy;
        for (int dx = -search_r; dx <= search_r; ++dx) {
            if (dx == 0 && dy == 0) continue;
            int nx = lx + dx;

            float dist2 = 0.0f;
            for (int py = -patch_r; py <= patch_r; ++py) {
                const int rowA = (ly + py) * tile_dim;
                const int rowB = (ny + py) * tile_dim;
                for (int px = -patch_r; px <= patch_r; ++px) {
                    float4 a = s_tile[rowA + (lx + px)];
                    float4 b = s_tile[rowB + (nx + px)];
                    float dr = a.x - b.x;
                    float dg = a.y - b.y;
                    float db = a.z - b.z;
                    dist2 += dr * dr + dg * dg + db * db;
                }
            }

            float weight = expf(-dist2 * inv_h2);
            if (weight > max_w) max_w = weight;
            float4 q = s_tile[ny * tile_dim + nx];
            sum_r += weight * q.x;
            sum_g += weight * q.y;
            sum_b += weight * q.z;
            sum_w += weight;
        }
    }

    float center_w = fmaxf(max_w, 1e-4f);
    float4 c = s_tile[ly * tile_dim + lx];
    sum_r += center_w * c.x;
    sum_g += center_w * c.y;
    sum_b += center_w * c.z;
    sum_w += center_w;

    float inv_w = (sum_w > 1e-8f) ? (1.0f / sum_w) : 1.0f;
    output[y * w + x] = make_float4(
        clamp01(sum_r * inv_w),
        clamp01(sum_g * inv_w),
        clamp01(sum_b * inv_w),
        1.0f
    );
}

bool is_cuda_available(std::string& out_gpu_name) {
    int count = 0;
    if (cudaGetDeviceCount(&count) != cudaSuccess || count <= 0) {
        return false;
    }
    cudaDeviceProp prop{};
    if (cudaGetDeviceProperties(&prop, 0) == cudaSuccess) {
        out_gpu_name = std::string(prop.name) + " (SM " +
                       std::to_string(prop.major) + "." + std::to_string(prop.minor) + ")";
    } else {
        out_gpu_name = "NVIDIA CUDA GPU";
    }
    return true;
}

#define CUDA_CHECK(call) do {                                        \
    cudaError_t _e = (call);                                         \
    if (_e != cudaSuccess) {                                         \
        res.ok = false;                                              \
        res.error_msg = std::string("CUDA error: ") + cudaGetErrorString(_e); \
        return res;                                                  \
    }                                                                \
} while (0)

struct CudaResources {
    float4* d_raw = nullptr;
    float4* d_denoised = nullptr;
    unsigned long long* d_rays = nullptr;
    cudaEvent_t ev_s = nullptr;
    cudaEvent_t ev_e = nullptr;

    ~CudaResources() {
        if (ev_s) cudaEventDestroy(ev_s);
        if (ev_e) cudaEventDestroy(ev_e);
        if (d_rays) cudaFree(d_rays);
        if (d_denoised) cudaFree(d_denoised);
        if (d_raw) cudaFree(d_raw);
    }
};

PipelineResult run_pipeline_cuda(const JobRequestHeader& req,
                                 const std::vector<uint8_t>& payload,
                                 bool keep_float_buffers) {
    // OP_POSTFX_BLOOM is a CPU-dedicated OpenMP pass (delegate cleanly even if requested on a GPU node)
    if (req.opcode == OP_POSTFX_BLOOM) {
        JobRequestHeader cpu_req = req;
        cpu_req.mode = MODE_CPU_OMP;
        return run_pipeline_cpu(cpu_req, payload, keep_float_buffers);
    }

    PipelineResult res;
    auto t_start = Clock::now();

    std::string gpu_name;
    if (!is_cuda_available(gpu_name)) {
        res.ok = false;
        res.error_msg = "No CUDA GPU detected";
        return res;
    }
    bool use_shared = (req.mode == MODE_CUDA_SHARED);
    res.device_name = gpu_name + (use_shared ? " [SharedMem]" : " [GlobalMem]");

    uint32_t full_w = req.width;
    uint32_t full_h = req.height;
    uint32_t tx = 0, ty = 0, tw = 0, th = 0;
    std::vector<FloatRGB> host_raw;
    std::vector<FloatRGB> host_denoised;
    bool run_nlm = (req.opcode == OP_DENOISE_IMAGE) || (req.nlm_enabled != 0);

    CudaResources cu;

    if (req.opcode == OP_PATH_TRACE) {
        full_w = std::min(std::max(full_w, 64u), 3840u);
        full_h = std::min(std::max(full_h, 64u), 2160u);
        tx = std::min(req.tile_x, full_w - 1u);
        ty = std::min(req.tile_y, full_h - 1u);
        tw = (req.tile_w == 0) ? (full_w - tx) : std::min(req.tile_w, full_w - tx);
        th = (req.tile_h == 0) ? (full_h - ty) : std::min(req.tile_h, full_h - ty);
    } else if (req.opcode == OP_DENOISE_IMAGE) {
        std::string dec_err;
        if (!decode_image_to_float_rgb(payload.data(), payload.size(), host_raw, tw, th, dec_err)) {
            res.ok = false;
            res.error_msg = dec_err;
            return res;
        }
        full_w = tw;
        full_h = th;
    } else {
        res.ok = false;
        res.error_msg = "Unsupported opcode";
        return res;
    }

    res.width = tw;
    res.height = th;
    size_t num_pixels = static_cast<size_t>(tw) * th;
    size_t buf_bytes  = num_pixels * sizeof(float4);
    dim3 block(BLOCK_DIM, BLOCK_DIM);
    dim3 grid((tw + BLOCK_DIM - 1) / BLOCK_DIM, (th + BLOCK_DIM - 1) / BLOCK_DIM);

    CUDA_CHECK(cudaEventCreate(&cu.ev_s));
    CUDA_CHECK(cudaEventCreate(&cu.ev_e));
    CUDA_CHECK(cudaMalloc(&cu.d_raw, buf_bytes));
    if (run_nlm) {
        CUDA_CHECK(cudaMalloc(&cu.d_denoised, buf_bytes));
    }

    if (req.opcode == OP_PATH_TRACE) {
        uint32_t spp = std::min(std::max(req.spp, 1u), 2048u);
        uint32_t bounces = std::min(std::max(req.max_bounces, 1u), 32u);
        SceneData scene;
        build_scene(req.scene_id, full_w, full_h, req.cam_yaw, req.cam_pitch, req.cam_dist, scene);

        CUDA_CHECK(cudaMalloc(&cu.d_rays, sizeof(unsigned long long)));
        CUDA_CHECK(cudaMemset(cu.d_rays, 0, sizeof(unsigned long long)));

        CUDA_CHECK(cudaEventRecord(cu.ev_s));
        CUDA_CHECK(cudaMemcpyToSymbol(c_scene, &scene, sizeof(SceneData)));
        CUDA_CHECK(cudaEventRecord(cu.ev_e));
        CUDA_CHECK(cudaEventSynchronize(cu.ev_e));
        float h2d_ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&h2d_ms, cu.ev_s, cu.ev_e));
        res.t_h2d_ms = h2d_ms;

        CUDA_CHECK(cudaEventRecord(cu.ev_s));
        pathtrace_kernel<<<grid, block>>>(cu.d_raw, cu.d_rays,
                                          static_cast<int>(full_w), static_cast<int>(full_h),
                                          static_cast<int>(tx), static_cast<int>(ty),
                                          static_cast<int>(tw), static_cast<int>(th),
                                          spp, bounces, req.seed);
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaEventRecord(cu.ev_e));
        CUDA_CHECK(cudaEventSynchronize(cu.ev_e));
        float rt_ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&rt_ms, cu.ev_s, cu.ev_e));
        res.t_raytrace_ms = rt_ms;

        unsigned long long h_rays = 0;
        CUDA_CHECK(cudaMemcpy(&h_rays, cu.d_rays, sizeof(unsigned long long), cudaMemcpyDeviceToHost));
        res.rays_cast = static_cast<uint64_t>(h_rays);
    } else {
        CUDA_CHECK(cudaEventRecord(cu.ev_s));
        CUDA_CHECK(cudaMemcpy(cu.d_raw, host_raw.data(), buf_bytes, cudaMemcpyHostToDevice));
        CUDA_CHECK(cudaEventRecord(cu.ev_e));
        CUDA_CHECK(cudaEventSynchronize(cu.ev_e));
        float h2d_ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&h2d_ms, cu.ev_s, cu.ev_e));
        res.t_h2d_ms = h2d_ms;
    }

    if (run_nlm) {
        int patch_r  = static_cast<int>(std::min(std::max(req.nlm_patch_radius, 1u), 4u));
        int search_r = static_cast<int>(std::min(std::max(req.nlm_search_radius, 1u), 12u));
        float h_val  = std::min(std::max(req.nlm_h, 0.01f), 1.0f);
        float patch_area = static_cast<float>((2 * patch_r + 1) * (2 * patch_r + 1)) * 3.0f;
        float inv_h2 = 1.0f / (h_val * h_val * patch_area);

        int halo = search_r + patch_r;
        int tile_dim = BLOCK_DIM + 2 * halo;
        size_t smem_bytes = static_cast<size_t>(tile_dim) * tile_dim * sizeof(float4);

        CUDA_CHECK(cudaEventRecord(cu.ev_s));
        if (use_shared && smem_bytes <= 48u * 1024u) {
            nlm_shared_kernel<<<grid, block, smem_bytes>>>(cu.d_raw, cu.d_denoised,
                                                           static_cast<int>(tw), static_cast<int>(th),
                                                           patch_r, search_r, inv_h2);
        } else {
            nlm_global_kernel<<<grid, block>>>(cu.d_raw, cu.d_denoised,
                                               static_cast<int>(tw), static_cast<int>(th),
                                               patch_r, search_r, inv_h2);
        }
        CUDA_CHECK(cudaGetLastError());
        CUDA_CHECK(cudaEventRecord(cu.ev_e));
        CUDA_CHECK(cudaEventSynchronize(cu.ev_e));
        float dn_ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&dn_ms, cu.ev_s, cu.ev_e));
        res.t_denoise_ms = dn_ms;
    }

    host_raw.resize(num_pixels);
    if (run_nlm) host_denoised.resize(num_pixels);

    CUDA_CHECK(cudaEventRecord(cu.ev_s));
    if (req.opcode == OP_PATH_TRACE) {
        CUDA_CHECK(cudaMemcpy(host_raw.data(), cu.d_raw, buf_bytes, cudaMemcpyDeviceToHost));
    }
    if (run_nlm) {
        CUDA_CHECK(cudaMemcpy(host_denoised.data(), cu.d_denoised, buf_bytes, cudaMemcpyDeviceToHost));
    }
    CUDA_CHECK(cudaEventRecord(cu.ev_e));
    CUDA_CHECK(cudaEventSynchronize(cu.ev_e));
    float d2h_ms = 0.0f;
    CUDA_CHECK(cudaEventElapsedTime(&d2h_ms, cu.ev_s, cu.ev_e));
    res.t_d2h_ms = d2h_ms;

    {
        int jpg_q = (num_pixels > 2000000u) ? 76 : 88;
        auto t_enc = Clock::now();
        if (!encode_float_rgb_to_jpeg(host_raw, tw, th, jpg_q, res.raw_jpeg)) {
            res.ok = false;
            res.error_msg = "Failed to encode raw JPEG";
            return res;
        }
        if (run_nlm) {
            if (!encode_float_rgb_to_jpeg(host_denoised, tw, th, jpg_q, res.denoised_jpeg)) {
                res.ok = false;
                res.error_msg = "Failed to encode denoised JPEG";
                return res;
            }
        }
        res.t_encode_ms = ms_since(t_enc);
    }

    if (keep_float_buffers) {
        res.raw_floats = std::move(host_raw);
        if (run_nlm) res.denoised_floats = std::move(host_denoised);
    }

    res.t_total_ms = ms_since(t_start);
    res.ok = true;
    return res;
}

} // namespace gpur
