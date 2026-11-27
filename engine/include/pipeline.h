#pragma once
#include "protocol.h"
#include <cstdint>
#include <string>
#include <vector>

namespace gpur {

struct FloatRGB {
    float r, g, b, a;
};

struct PipelineResult {
    bool                 ok = false;
    std::string          error_msg;
    std::string          device_name;
    uint32_t             width  = 0;
    uint32_t             height = 0;
    double               t_raytrace_ms = 0.0;
    double               t_denoise_ms  = 0.0;
    double               t_h2d_ms      = 0.0;
    double               t_d2h_ms      = 0.0;
    double               t_encode_ms   = 0.0;
    double               t_total_ms    = 0.0;
    uint64_t             rays_cast     = 0;
    std::vector<uint8_t> raw_jpeg;
    std::vector<uint8_t> denoised_jpeg;
    // Optional raw float buffers kept when keep_float_buffers = true (used by --self-test)
    std::vector<FloatRGB> raw_floats;
    std::vector<FloatRGB> denoised_floats;
};

uint32_t get_cpu_thread_count();
bool     is_cuda_available(std::string& out_gpu_name);
uint32_t get_capabilities_mask();

// Helper to encode FloatRGB [0,1] buffer into JPEG bytes in memory
bool encode_float_rgb_to_jpeg(const std::vector<FloatRGB>& img, uint32_t w, uint32_t h,
                              int quality, std::vector<uint8_t>& out_jpeg);

// Helper to decode uploaded JPG/PNG payload into FloatRGB [0,1]
bool decode_image_to_float_rgb(const uint8_t* data, size_t len,
                               std::vector<FloatRGB>& out_img, uint32_t& out_w, uint32_t& out_h,
                               std::string& out_err);

// Execute on CPU (MODE_CPU_SEQ or MODE_CPU_OMP)
PipelineResult run_pipeline_cpu(const JobRequestHeader& req,
                                const std::vector<uint8_t>& payload,
                                bool keep_float_buffers = false);

// Execute on CUDA (MODE_CUDA_GLOBAL or MODE_CUDA_SHARED)
PipelineResult run_pipeline_cuda(const JobRequestHeader& req,
                                 const std::vector<uint8_t>& payload,
                                 bool keep_float_buffers = false);

} // namespace gpur
