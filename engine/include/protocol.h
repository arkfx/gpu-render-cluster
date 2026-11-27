#pragma once
#include <cstdint>

namespace gpur {

static constexpr uint32_t PROTOCOL_MAGIC   = 0x47505552u; // "GPUR"
static constexpr uint32_t PROTOCOL_VERSION = 1u;

enum Opcode : uint32_t {
    OP_PING          = 0u,
    OP_PATH_TRACE    = 1u,
    OP_DENOISE_IMAGE = 2u,
    OP_POSTFX_BLOOM  = 3u
};

enum ExecMode : uint32_t {
    MODE_CPU_SEQ     = 0u,
    MODE_CPU_OMP     = 1u,
    MODE_CUDA_GLOBAL = 2u,
    MODE_CUDA_SHARED = 3u
};

enum CapabilityBits : uint32_t {
    CAP_CPU_SEQ      = 1u << 0,
    CAP_CPU_OMP      = 1u << 1,
    CAP_CUDA_GLOBAL  = 1u << 2,
    CAP_CUDA_SHARED  = 1u << 3
};

enum SceneId : uint32_t {
    SCENE_SPHERES   = 0u,
    SCENE_CORNELL   = 1u,
    SCENE_STUDIO    = 2u,
    SCENE_PLANETARY = 3u,
    SCENE_PRISM     = 4u,
    SCENE_PYRAMID   = 5u
};

#pragma pack(push, 1)
struct JobRequestHeader {
    uint32_t magic;
    uint32_t version;
    uint32_t opcode;
    uint32_t mode;
    uint32_t scene_id;
    uint32_t width;
    uint32_t height;
    uint32_t spp;
    uint32_t max_bounces;
    float    cam_yaw;
    float    cam_pitch;
    float    cam_dist;
    uint32_t nlm_enabled;
    uint32_t nlm_patch_radius;
    uint32_t nlm_search_radius;
    float    nlm_h;
    uint32_t seed;
    uint32_t payload_bytes; // 0 for OP_PATH_TRACE / OP_PING; encoded image bytes for OP_DENOISE_IMAGE / OP_POSTFX_BLOOM
    uint32_t tile_x;        // Bucket X offset (0 for full frame)
    uint32_t tile_y;        // Bucket Y offset (0 for full frame)
    uint32_t tile_w;        // Bucket width (0 = full width)
    uint32_t tile_h;        // Bucket height (0 = full height)
};

struct JobResponseHeader {
    uint32_t magic;
    uint32_t version;
    uint32_t status;         // 0 = OK, non-zero = error code
    uint32_t capabilities;   // bitmask of CapabilityBits
    uint32_t cpu_threads;    // OpenMP max threads
    uint32_t width;
    uint32_t height;
    double   t_raytrace_ms;
    double   t_denoise_ms;
    double   t_h2d_ms;
    double   t_d2h_ms;
    double   t_encode_ms;
    double   t_total_ms;
    uint64_t rays_cast;
    uint32_t raw_jpeg_bytes;
    uint32_t denoised_jpeg_bytes;
    char     device_name[64];
    char     error_msg[128];
};
#pragma pack(pop)

} // namespace gpur
