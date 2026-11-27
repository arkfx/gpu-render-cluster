#include "pipeline.h"
#include "math_scene.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <thread>

#ifdef _OPENMP
#include <omp.h>
#endif

#define STB_IMAGE_IMPLEMENTATION
#include "../third_party/stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "../third_party/stb_image_write.h"

namespace gpur {

using Clock = std::chrono::steady_clock;

static double ms_since(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

uint32_t get_cpu_thread_count() {
#ifdef _OPENMP
    return static_cast<uint32_t>(std::max(1, omp_get_max_threads()));
#else
    unsigned int tc = std::thread::hardware_concurrency();
    return tc > 0 ? tc : 1u;
#endif
}

uint32_t get_capabilities_mask() {
    uint32_t mask = CAP_CPU_SEQ;
#ifdef _OPENMP
    mask |= CAP_CPU_OMP;
#endif
    std::string gpu_name;
    if (is_cuda_available(gpu_name)) {
        mask |= CAP_CUDA_GLOBAL | CAP_CUDA_SHARED;
    }
    return mask;
}

static void jpeg_write_cb(void* context, void* data, int size) {
    auto* out = static_cast<std::vector<uint8_t>*>(context);
    const auto* bytes = static_cast<const uint8_t*>(data);
    out->insert(out->end(), bytes, bytes + size);
}

bool encode_float_rgb_to_jpeg(const std::vector<FloatRGB>& img, uint32_t w, uint32_t h,
                              int quality, std::vector<uint8_t>& out_jpeg) {
    out_jpeg.clear();
    if (img.size() < static_cast<size_t>(w) * h) return false;
    std::vector<uint8_t> rgb(static_cast<size_t>(w) * h * 3);
    for (size_t i = 0; i < static_cast<size_t>(w) * h; ++i) {
        rgb[i * 3 + 0] = static_cast<uint8_t>(std::round(clamp01(img[i].r) * 255.0f));
        rgb[i * 3 + 1] = static_cast<uint8_t>(std::round(clamp01(img[i].g) * 255.0f));
        rgb[i * 3 + 2] = static_cast<uint8_t>(std::round(clamp01(img[i].b) * 255.0f));
    }
    out_jpeg.reserve(static_cast<size_t>(w) * h / 4);
    int ok = stbi_write_jpg_to_func(jpeg_write_cb, &out_jpeg,
                                    static_cast<int>(w), static_cast<int>(h), 3,
                                    rgb.data(), quality);
    return ok != 0;
}

bool decode_image_to_float_rgb(const uint8_t* data, size_t len,
                               std::vector<FloatRGB>& out_img, uint32_t& out_w, uint32_t& out_h,
                               std::string& out_err) {
    if (!data || len == 0) {
        out_err = "Empty image payload";
        return false;
    }
    int w = 0, h = 0, comp = 0;
    unsigned char* pixels = stbi_load_from_memory(data, static_cast<int>(len), &w, &h, &comp, 3);
    if (!pixels || w <= 0 || h <= 0) {
        out_err = "Failed to decode image (unsupported format or corrupt data)";
        return false;
    }
    if (w > 4096 || h > 4096) {
        stbi_image_free(pixels);
        out_err = "Image exceeds maximum dimension (4096x4096)";
        return false;
    }
    out_w = static_cast<uint32_t>(w);
    out_h = static_cast<uint32_t>(h);
    out_img.resize(static_cast<size_t>(w) * h);
    const float inv255 = 1.0f / 255.0f;
    for (size_t i = 0; i < static_cast<size_t>(w) * h; ++i) {
        out_img[i] = FloatRGB{
            pixels[i * 3 + 0] * inv255,
            pixels[i * 3 + 1] * inv255,
            pixels[i * 3 + 2] * inv255,
            1.0f
        };
    }
    stbi_image_free(pixels);
    return true;
}

static void pathtrace_cpu(const SceneData& scene,
                          uint32_t full_w, uint32_t full_h,
                          uint32_t tile_x, uint32_t tile_y, uint32_t tile_w, uint32_t tile_h,
                          uint32_t spp, uint32_t max_bounces, uint32_t seed,
                          bool use_omp, std::vector<FloatRGB>& out_img, uint64_t& total_rays) {
    out_img.resize(static_cast<size_t>(tile_w) * tile_h);
    uint64_t rays_acc = 0;

    auto render_row = [&](int ly) {
        uint64_t row_rays = 0;
        int y = static_cast<int>(tile_y) + ly;
        for (int lx = 0; lx < static_cast<int>(tile_w); ++lx) {
            int x = static_cast<int>(tile_x) + lx;
            Pcg32 rng;
            uint64_t pix_idx = static_cast<uint64_t>(y) * full_w + static_cast<uint64_t>(x);
            rng.init(pix_idx ^ (static_cast<uint64_t>(seed) * 0x9E3779B97F4A7C15ULL), pix_idx + 17ULL);

            Vec3 col(0.0f, 0.0f, 0.0f);
            uint32_t pix_rays = 0;
            for (uint32_t s = 0; s < spp; ++s) {
                float u = (static_cast<float>(x) + rng.next_f()) / static_cast<float>(full_w);
                float v = (static_cast<float>(full_h - 1 - y) + rng.next_f()) / static_cast<float>(full_h);
                Vec3 dir = scene.cam.lower_left + scene.cam.horizontal * u + scene.cam.vertical * v - scene.cam.origin;
                Ray ray(scene.cam.origin, normalize3(dir));
                col += trace_path(ray, scene, static_cast<int>(max_bounces), rng, pix_rays);
            }
            col = col / static_cast<float>(spp);
            Vec3 mapped = tonemap_gamma(col);
            out_img[static_cast<size_t>(ly) * tile_w + lx] = FloatRGB{mapped.x, mapped.y, mapped.z, 1.0f};
            row_rays += pix_rays;
        }
        return row_rays;
    };

    if (use_omp) {
#ifdef _OPENMP
        #pragma omp parallel for schedule(dynamic, 1) reduction(+:rays_acc)
        for (int ly = 0; ly < static_cast<int>(tile_h); ++ly) {
            rays_acc += render_row(ly);
        }
#else
        for (int ly = 0; ly < static_cast<int>(tile_h); ++ly) {
            rays_acc += render_row(ly);
        }
#endif
    } else {
        for (int ly = 0; ly < static_cast<int>(tile_h); ++ly) {
            rays_acc += render_row(ly);
        }
    }

    total_rays = rays_acc;
}

static void nlm_denoise_cpu(const std::vector<FloatRGB>& input, std::vector<FloatRGB>& output,
                            int w, int h, int patch_r, int search_r, float h_param, bool use_omp) {
    output.resize(input.size());
    const float patch_area = static_cast<float>((2 * patch_r + 1) * (2 * patch_r + 1)) * 3.0f;
    const float inv_h2 = 1.0f / (fmaxf(h_param, 1e-4f) * fmaxf(h_param, 1e-4f) * patch_area);

    auto process_row = [&](int y) {
        for (int x = 0; x < w; ++x) {
            float sum_r = 0.0f, sum_g = 0.0f, sum_b = 0.0f;
            float sum_w = 0.0f;
            float max_w = 0.0f;

            for (int dy = -search_r; dy <= search_r; ++dy) {
                int ny = std::min(std::max(y + dy, 0), h - 1);
                for (int dx = -search_r; dx <= search_r; ++dx) {
                    if (dx == 0 && dy == 0) continue;
                    int nx = std::min(std::max(x + dx, 0), w - 1);

                    float dist2 = 0.0f;
                    for (int py = -patch_r; py <= patch_r; ++py) {
                        int ay = std::min(std::max(y + py, 0), h - 1);
                        int by = std::min(std::max(y + dy + py, 0), h - 1);
                        const FloatRGB* rowA = &input[static_cast<size_t>(ay) * w];
                        const FloatRGB* rowB = &input[static_cast<size_t>(by) * w];
                        for (int px = -patch_r; px <= patch_r; ++px) {
                            int ax = std::min(std::max(x + px, 0), w - 1);
                            int bx = std::min(std::max(x + dx + px, 0), w - 1);
                            float dr = rowA[ax].r - rowB[bx].r;
                            float dg = rowA[ax].g - rowB[bx].g;
                            float db = rowA[ax].b - rowB[bx].b;
                            dist2 += dr * dr + dg * dg + db * db;
                        }
                    }

                    float weight = expf(-dist2 * inv_h2);
                    if (weight > max_w) max_w = weight;
                    const FloatRGB& q = input[static_cast<size_t>(ny) * w + nx];
                    sum_r += weight * q.r;
                    sum_g += weight * q.g;
                    sum_b += weight * q.b;
                    sum_w += weight;
                }
            }

            float center_w = fmaxf(max_w, 1e-4f);
            const FloatRGB& c = input[static_cast<size_t>(y) * w + x];
            sum_r += center_w * c.r;
            sum_g += center_w * c.g;
            sum_b += center_w * c.b;
            sum_w += center_w;

            float inv_w = (sum_w > 1e-8f) ? (1.0f / sum_w) : 1.0f;
            output[static_cast<size_t>(y) * w + x] = FloatRGB{
                clamp01(sum_r * inv_w),
                clamp01(sum_g * inv_w),
                clamp01(sum_b * inv_w),
                1.0f
            };
        }
    };

    if (use_omp) {
#ifdef _OPENMP
        #pragma omp parallel for schedule(dynamic, 1)
        for (int y = 0; y < h; ++y) {
            process_row(y);
        }
#else
        for (int y = 0; y < h; ++y) {
            process_row(y);
        }
#endif
    } else {
        for (int y = 0; y < h; ++y) {
            process_row(y);
        }
    }
}

// CPU-dedicated Cinematic Bloom + Subtle Unsharp Mask + Vignette (runs in parallel with GPU NLM!)
static void postfx_bloom_cpu(const std::vector<FloatRGB>& input, std::vector<FloatRGB>& out_glow,
                             std::vector<FloatRGB>& out_composited,
                             int w, int h, float strength, bool use_omp) {
    const size_t n = input.size();
    std::vector<FloatRGB> bright(n);
    std::vector<FloatRGB> temp(n);
    out_glow.resize(n);
    out_composited.resize(n);

    // 1. Soft highlight extraction
    const float thresh = 0.62f;
    #ifdef _OPENMP
    #pragma omp parallel for if(use_omp) schedule(static)
    #endif
    for (int i = 0; i < static_cast<int>(n); ++i) {
        const FloatRGB& p = input[i];
        float lum = 0.2126f * p.r + 0.7152f * p.g + 0.0722f * p.b;
        float k = fmaxf(0.0f, lum - thresh) / fmaxf(1.0f - thresh, 1e-4f);
        k = k * k;
        bright[i] = FloatRGB{p.r * k, p.g * k, p.b * k, 1.0f};
    }

    // 2. Separable wide Gaussian blur (radius 14) for creamy optical bloom
    const int rad = 14;
    const float sigma = 6.5f;
    float weights[rad * 2 + 1];
    float wsum = 0.0f;
    for (int i = -rad; i <= rad; ++i) {
        float val = expf(-(i * i) / (2.0f * sigma * sigma));
        weights[i + rad] = val;
        wsum += val;
    }
    for (int i = 0; i <= rad * 2; ++i) weights[i] /= wsum;

    // Horizontal pass
    #ifdef _OPENMP
    #pragma omp parallel for if(use_omp) schedule(static)
    #endif
    for (int y = 0; y < h; ++y) {
        for (int x = 0; x < w; ++x) {
            float sr = 0, sg = 0, sb = 0;
            for (int k = -rad; k <= rad; ++k) {
                int sx = std::min(std::max(x + k, 0), w - 1);
                const FloatRGB& c = bright[static_cast<size_t>(y) * w + sx];
                float wt = weights[k + rad];
                sr += c.r * wt; sg += c.g * wt; sb += c.b * wt;
            }
            temp[static_cast<size_t>(y) * w + x] = FloatRGB{sr, sg, sb, 1.0f};
        }
    }

    // Vertical pass
    #ifdef _OPENMP
    #pragma omp parallel for if(use_omp) schedule(static)
    #endif
    for (int y = 0; y < h; ++y) {
        for (int x = 0; x < w; ++x) {
            float sr = 0, sg = 0, sb = 0;
            for (int k = -rad; k <= rad; ++k) {
                int sy = std::min(std::max(y + k, 0), h - 1);
                const FloatRGB& c = temp[static_cast<size_t>(sy) * w + x];
                float wt = weights[k + rad];
                sr += c.r * wt; sg += c.g * wt; sb += c.b * wt;
            }
            out_glow[static_cast<size_t>(y) * w + x] = FloatRGB{
                clamp01(sr * strength),
                clamp01(sg * strength),
                clamp01(sb * strength),
                1.0f
            };
        }
    }

    // 3. Composite with gentle vignette + mild contrast pop
    const float inv_w = 1.0f / std::max(1, w);
    const float inv_h = 1.0f / std::max(1, h);
    #ifdef _OPENMP
    #pragma omp parallel for if(use_omp) schedule(static)
    #endif
    for (int y = 0; y < h; ++y) {
        float ny = (static_cast<float>(y) * inv_h - 0.5f) * 2.0f;
        for (int x = 0; x < w; ++x) {
            float nx = (static_cast<float>(x) * inv_w - 0.5f) * 2.0f;
            float vig = 1.0f - 0.16f * fminf(1.0f, nx * nx + ny * ny);
            size_t idx = static_cast<size_t>(y) * w + x;
            const FloatRGB& base = input[idx];
            const FloatRGB& gl = out_glow[idx];
            // Screen-like bloom blend (never harshly clips highlights)
            float r = (1.0f - (1.0f - clamp01(base.r)) * (1.0f - clamp01(gl.r))) * vig;
            float g = (1.0f - (1.0f - clamp01(base.g)) * (1.0f - clamp01(gl.g))) * vig;
            float b = (1.0f - (1.0f - clamp01(base.b)) * (1.0f - clamp01(gl.b))) * vig;
            out_composited[idx] = FloatRGB{clamp01(r), clamp01(g), clamp01(b), 1.0f};
        }
    }
}

PipelineResult run_pipeline_cpu(const JobRequestHeader& req,
                                const std::vector<uint8_t>& payload,
                                bool keep_float_buffers) {
    PipelineResult res;
    auto t_start = Clock::now();
    bool use_omp = (req.mode == MODE_CPU_OMP);

    uint32_t threads = use_omp ? get_cpu_thread_count() : 1u;
    res.device_name = use_omp
        ? ("CPU OpenMP (" + std::to_string(threads) + " threads)")
        : "CPU Sequential (1 thread)";

    std::vector<FloatRGB> raw_img;
    uint32_t out_w = req.width;
    uint32_t out_h = req.height;

    if (req.opcode == OP_PATH_TRACE) {
        uint32_t full_w = std::min(std::max(req.width, 64u), 3840u);
        uint32_t full_h = std::min(std::max(req.height, 64u), 2160u);
        uint32_t spp = std::min(std::max(req.spp, 1u), 2048u);
        uint32_t bounces = std::min(std::max(req.max_bounces, 1u), 32u);

        uint32_t tx = std::min(req.tile_x, full_w - 1u);
        uint32_t ty = std::min(req.tile_y, full_h - 1u);
        uint32_t tw = (req.tile_w == 0) ? (full_w - tx) : std::min(req.tile_w, full_w - tx);
        uint32_t th = (req.tile_h == 0) ? (full_h - ty) : std::min(req.tile_h, full_h - ty);
        out_w = tw;
        out_h = th;

        SceneData scene;
        build_scene(req.scene_id, full_w, full_h, req.cam_yaw, req.cam_pitch, req.cam_dist, scene);

        auto t_rt = Clock::now();
        pathtrace_cpu(scene, full_w, full_h, tx, ty, tw, th, spp, bounces, req.seed, use_omp, raw_img, res.rays_cast);
        res.t_raytrace_ms = ms_since(t_rt);
    } else if (req.opcode == OP_DENOISE_IMAGE || req.opcode == OP_POSTFX_BLOOM) {
        std::string dec_err;
        if (!decode_image_to_float_rgb(payload.data(), payload.size(), raw_img, out_w, out_h, dec_err)) {
            res.ok = false;
            res.error_msg = dec_err;
            return res;
        }
    } else {
        res.ok = false;
        res.error_msg = "Unsupported opcode";
        return res;
    }

    res.width = out_w;
    res.height = out_h;

    if (req.opcode == OP_POSTFX_BLOOM) {
        std::vector<FloatRGB> glow_map;
        std::vector<FloatRGB> composited;
        float strength = (req.nlm_h > 0.01f) ? std::min(req.nlm_h * 4.5f, 2.2f) : 0.85f;
        auto t_fx = Clock::now();
        postfx_bloom_cpu(raw_img, glow_map, composited, static_cast<int>(out_w), static_cast<int>(out_h), strength, use_omp);
        res.t_denoise_ms = ms_since(t_fx);

        int jpg_q = (static_cast<size_t>(out_w) * out_h > 2000000u) ? 76 : 88;
        auto t_enc = Clock::now();
        // raw_jpeg carries the additive glow map; denoised_jpeg carries the composited result
        if (!encode_float_rgb_to_jpeg(glow_map, out_w, out_h, jpg_q, res.raw_jpeg) ||
            !encode_float_rgb_to_jpeg(composited, out_w, out_h, jpg_q, res.denoised_jpeg)) {
            res.ok = false;
            res.error_msg = "Failed to encode PostFX JPEG";
            return res;
        }
        res.t_encode_ms = ms_since(t_enc);
        res.t_total_ms  = ms_since(t_start);
        res.ok = true;
        return res;
    }

    std::vector<FloatRGB> denoised_img;
    bool run_nlm = (req.opcode == OP_DENOISE_IMAGE) || (req.nlm_enabled != 0);
    if (run_nlm) {
        int patch_r  = static_cast<int>(std::min(std::max(req.nlm_patch_radius, 1u), 4u));
        int search_r = static_cast<int>(std::min(std::max(req.nlm_search_radius, 1u), 12u));
        float h_val  = std::min(std::max(req.nlm_h, 0.01f), 1.0f);

        auto t_dn = Clock::now();
        nlm_denoise_cpu(raw_img, denoised_img, static_cast<int>(out_w), static_cast<int>(out_h),
                        patch_r, search_r, h_val, use_omp);
        res.t_denoise_ms = ms_since(t_dn);
    }

    int jpg_q = (static_cast<size_t>(out_w) * out_h > 2000000u) ? 76 : 88;
    auto t_enc = Clock::now();
    if (!encode_float_rgb_to_jpeg(raw_img, out_w, out_h, jpg_q, res.raw_jpeg)) {
        res.ok = false;
        res.error_msg = "Failed to encode raw JPEG";
        return res;
    }
    if (run_nlm) {
        if (!encode_float_rgb_to_jpeg(denoised_img, out_w, out_h, jpg_q, res.denoised_jpeg)) {
            res.ok = false;
            res.error_msg = "Failed to encode denoised JPEG";
            return res;
        }
    }
    res.t_encode_ms = ms_since(t_enc);
    res.t_total_ms  = ms_since(t_start);

    if (keep_float_buffers) {
        res.raw_floats = std::move(raw_img);
        if (run_nlm) res.denoised_floats = std::move(denoised_img);
    }

    res.ok = true;
    return res;
}

} // namespace gpur
