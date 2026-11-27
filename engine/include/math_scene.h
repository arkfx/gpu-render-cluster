#pragma once
#include <cmath>
#include <cstdint>

#ifdef __CUDACC__
#define HD __host__ __device__
#else
#define HD
#endif

namespace gpur {

static constexpr float PI_F = 3.14159265358979323846f;
static constexpr int MAX_SPHERES = 44;

enum MatType : int {
    MAT_LAMBERTIAN = 0,
    MAT_METAL      = 1,
    MAT_DIELECTRIC = 2,
    MAT_EMISSIVE   = 3
};

struct Vec3 {
    float x, y, z;

    HD Vec3() = default;
    HD constexpr Vec3(float a) : x(a), y(a), z(a) {}
    HD constexpr Vec3(float a, float b, float c) : x(a), y(b), z(c) {}

    HD Vec3 operator-() const { return Vec3(-x, -y, -z); }
    HD Vec3 operator+(const Vec3& o) const { return Vec3(x + o.x, y + o.y, z + o.z); }
    HD Vec3 operator-(const Vec3& o) const { return Vec3(x - o.x, y - o.y, z - o.z); }
    HD Vec3 operator*(const Vec3& o) const { return Vec3(x * o.x, y * o.y, z * o.z); }
    HD Vec3 operator*(float t) const { return Vec3(x * t, y * t, z * t); }
    HD Vec3 operator/(float t) const { float inv = 1.0f / t; return Vec3(x * inv, y * inv, z * inv); }

    HD Vec3& operator+=(const Vec3& o) { x += o.x; y += o.y; z += o.z; return *this; }
    HD Vec3& operator*=(const Vec3& o) { x *= o.x; y *= o.y; z *= o.z; return *this; }
    HD Vec3& operator*=(float t) { x *= t; y *= t; z *= t; return *this; }
};

HD inline Vec3 operator*(float t, const Vec3& v) { return Vec3(t * v.x, t * v.y, t * v.z); }
HD inline float dot3(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
HD inline Vec3 cross3(const Vec3& a, const Vec3& b) {
    return Vec3(
        a.y * b.z - a.z * b.y,
        a.z * b.x - a.x * b.z,
        a.x * b.y - a.y * b.x
    );
}
HD inline float len_sq(const Vec3& v) { return dot3(v, v); }
HD inline float len3(const Vec3& v) { return sqrtf(len_sq(v)); }
HD inline Vec3 normalize3(const Vec3& v) {
    float l = len3(v);
    return (l > 1e-8f) ? (v / l) : Vec3(0.0f, 1.0f, 0.0f);
}
HD inline Vec3 reflect3(const Vec3& v, const Vec3& n) {
    return v - n * (2.0f * dot3(v, n));
}
HD inline Vec3 refract3(const Vec3& uv, const Vec3& n, float etai_over_etat) {
    float cos_theta = fminf(dot3(-uv, n), 1.0f);
    Vec3 r_out_perp = (uv + n * cos_theta) * etai_over_etat;
    float k = fabsf(1.0f - len_sq(r_out_perp));
    Vec3 r_out_parallel = n * (-sqrtf(k));
    return r_out_perp + r_out_parallel;
}
HD inline float schlick(float cosine, float ref_idx) {
    float r0 = (1.0f - ref_idx) / (1.0f + ref_idx);
    r0 = r0 * r0;
    float m = 1.0f - cosine;
    float m2 = m * m;
    return r0 + (1.0f - r0) * m2 * m2 * m;
}
HD inline float clamp01(float v) {
    return fminf(fmaxf(v, 0.0f), 1.0f);
}

// Deterministic PCG32 RNG — identical across CPU and CUDA
struct Pcg32 {
    uint64_t state;
    uint64_t inc;

    HD inline void init(uint64_t initstate, uint64_t initseq) {
        state = 0ULL;
        inc = (initseq << 1ULL) | 1ULL;
        next_u32();
        state += initstate;
        next_u32();
    }

    HD inline uint32_t next_u32() {
        uint64_t oldstate = state;
        state = oldstate * 6364136223846793005ULL + inc;
        uint32_t xorshifted = static_cast<uint32_t>(((oldstate >> 18u) ^ oldstate) >> 27u);
        uint32_t rot = static_cast<uint32_t>(oldstate >> 59u);
        return (xorshifted >> rot) | (xorshifted << ((~rot + 1u) & 31u));
    }

    HD inline float next_f() {
        return static_cast<float>(next_u32() >> 8) * (1.0f / 16777216.0f);
    }
};

HD inline Vec3 random_unit_vector(Pcg32& rng) {
    float z = rng.next_f() * 2.0f - 1.0f;
    float a = rng.next_f() * 2.0f * PI_F;
    float r = sqrtf(fmaxf(0.0f, 1.0f - z * z));
    return Vec3(r * cosf(a), r * sinf(a), z);
}

struct Ray {
    Vec3 origin;
    Vec3 dir;
    HD Ray() = default;
    HD Ray(const Vec3& o, const Vec3& d) : origin(o), dir(d) {}
    HD Vec3 at(float t) const { return origin + dir * t; }
};

struct Sphere {
    Vec3  center;
    float radius;
    Vec3  albedo;
    Vec3  emission;
    float fuzz;
    float ior;
    int   mat_type;
    int   checker;
};

struct CameraData {
    Vec3 origin;
    Vec3 lower_left;
    Vec3 horizontal;
    Vec3 vertical;
};

struct SceneData {
    Sphere     spheres[MAX_SPHERES];
    int        count;
    Vec3       sky_bottom;
    Vec3       sky_top;
    Vec3       look_at;
    float      fov_deg;
    CameraData cam;
};

inline void add_sphere(SceneData& s, Vec3 c, float r, int mat, Vec3 albedo,
                       Vec3 emission = Vec3(0.0f), float fuzz = 0.0f, float ior = 1.5f, int checker = 0) {
    if (s.count >= MAX_SPHERES) return;
    Sphere& sp = s.spheres[s.count++];
    sp.center = c;
    sp.radius = r;
    sp.albedo = albedo;
    sp.emission = emission;
    sp.fuzz = fuzz;
    sp.ior = ior;
    sp.mat_type = mat;
    sp.checker = checker;
}

inline void setup_camera(SceneData& scene, uint32_t width, uint32_t height,
                         float yaw_deg, float pitch_deg, float dist,
                         float min_pitch = 3.0f, float max_pitch = 72.0f,
                         float min_dist = 3.0f, float max_dist = 14.0f) {
    float pitch_clamped = fminf(fmaxf(pitch_deg, min_pitch), max_pitch);
    float dist_clamped  = fminf(fmaxf(dist, min_dist), max_dist);
    float yaw   = yaw_deg * (PI_F / 180.0f);
    float pitch = pitch_clamped * (PI_F / 180.0f);

    Vec3 offset(
        dist_clamped * cosf(pitch) * sinf(yaw),
        dist_clamped * sinf(pitch),
        dist_clamped * cosf(pitch) * cosf(yaw)
    );
    Vec3 lookfrom = scene.look_at + offset;
    // Prevent camera from ever dipping into the ground plane (y <= 0.25)
    if (lookfrom.y < 0.28f) lookfrom.y = 0.28f;

    Vec3 lookat = scene.look_at;
    Vec3 vup(0.0f, 1.0f, 0.0f);

    float aspect = static_cast<float>(width) / static_cast<float>(height);
    float theta = scene.fov_deg * (PI_F / 180.0f);
    float h = tanf(theta * 0.5f);
    float viewport_h = 2.0f * h;
    float viewport_w = aspect * viewport_h;

    Vec3 w = normalize3(lookfrom - lookat);
    Vec3 u = normalize3(cross3(vup, w));
    Vec3 v = cross3(w, u);

    scene.cam.origin     = lookfrom;
    scene.cam.horizontal = u * viewport_w;
    scene.cam.vertical   = v * viewport_h;
    scene.cam.lower_left = lookfrom - scene.cam.horizontal * 0.5f - scene.cam.vertical * 0.5f - w;
}

inline void build_scene(uint32_t scene_id, uint32_t width, uint32_t height,
                        float yaw_deg, float pitch_deg, float dist, SceneData& scene) {
    scene.count = 0;

    if (scene_id == 1u) {
        // Scene 1: Cornell Box (tight camera bounds so camera NEVER clips outside walls)
        scene.sky_bottom = Vec3(0.0f, 0.0f, 0.0f);
        scene.sky_top    = Vec3(0.0f, 0.0f, 0.0f);
        scene.look_at    = Vec3(0.0f, 1.30f, -0.30f);
        scene.fov_deg    = 44.0f;

        const float W = 1000.0f;
        add_sphere(scene, Vec3(0.0f, -W, 0.0f),          W, MAT_LAMBERTIAN, Vec3(0.78f, 0.78f, 0.78f)); // floor
        add_sphere(scene, Vec3(0.0f, 3.0f + W, 0.0f),    W, MAT_LAMBERTIAN, Vec3(0.78f, 0.78f, 0.78f)); // ceiling
        add_sphere(scene, Vec3(-2.6f - W, 1.5f, 0.0f),   W, MAT_LAMBERTIAN, Vec3(0.75f, 0.14f, 0.12f)); // left red wall
        add_sphere(scene, Vec3(2.6f + W, 1.5f, 0.0f),    W, MAT_LAMBERTIAN, Vec3(0.14f, 0.65f, 0.18f)); // right green wall
        add_sphere(scene, Vec3(0.0f, 1.5f, -2.6f - W),   W, MAT_LAMBERTIAN, Vec3(0.78f, 0.78f, 0.78f)); // back wall

        add_sphere(scene, Vec3(0.0f, 4.10f, -0.15f), 1.45f, MAT_EMISSIVE, Vec3(1.0f), Vec3(9.5f, 8.8f, 7.5f));

        add_sphere(scene, Vec3(-1.05f, 0.75f, -0.85f), 0.75f, MAT_METAL,      Vec3(0.92f, 0.92f, 0.96f), Vec3(0.0f), 0.04f);
        add_sphere(scene, Vec3( 0.95f, 0.70f, -0.35f), 0.70f, MAT_DIELECTRIC, Vec3(0.98f, 0.99f, 1.00f), Vec3(0.0f), 0.0f, 1.5f);
        add_sphere(scene, Vec3(-0.10f, 0.50f,  0.65f), 0.50f, MAT_LAMBERTIAN, Vec3(0.18f, 0.58f, 0.85f));
        add_sphere(scene, Vec3( 1.25f, 0.42f, -1.55f), 0.42f, MAT_METAL,      Vec3(0.92f, 0.64f, 0.25f), Vec3(0.0f), 0.18f);
        add_sphere(scene, Vec3(-1.45f, 0.36f,  0.75f), 0.36f, MAT_LAMBERTIAN, Vec3(0.92f, 0.78f, 0.24f));

        float box_yaw = fminf(fmaxf(yaw_deg, -22.0f), 22.0f);
        setup_camera(scene, width, height, box_yaw, pitch_deg, dist, 0.0f, 16.0f, 3.6f, 5.1f);
    } else if (scene_id == 2u) {
        // Scene 2: Neon Studio
        scene.sky_bottom = Vec3(0.02f, 0.025f, 0.045f);
        scene.sky_top    = Vec3(0.005f, 0.008f, 0.02f);
        scene.look_at    = Vec3(0.0f, 0.85f, 0.0f);
        scene.fov_deg    = 40.0f;

        add_sphere(scene, Vec3(0.0f, -1000.0f, 0.0f), 1000.0f, MAT_METAL, Vec3(0.16f, 0.18f, 0.22f), Vec3(0.0f), 0.12f);

        add_sphere(scene, Vec3( 0.0f, 0.95f,  0.0f),  0.95f, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.52f);
        add_sphere(scene, Vec3(-2.1f, 0.85f, -0.5f),  0.85f, MAT_METAL,      Vec3(0.92f, 0.94f, 0.98f), Vec3(0.0f), 0.03f);
        add_sphere(scene, Vec3( 2.1f, 0.85f, -0.5f),  0.85f, MAT_LAMBERTIAN, Vec3(0.86f, 0.86f, 0.90f));

        add_sphere(scene, Vec3(-2.3f, 2.25f,  1.2f),  0.52f, MAT_EMISSIVE, Vec3(1.0f), Vec3(0.4f, 9.5f, 14.0f));
        add_sphere(scene, Vec3( 2.3f, 2.25f,  1.2f),  0.52f, MAT_EMISSIVE, Vec3(1.0f), Vec3(14.0f, 1.2f, 8.5f));
        add_sphere(scene, Vec3( 0.0f, 2.85f, -2.4f),  0.65f, MAT_EMISSIVE, Vec3(1.0f), Vec3(12.0f, 6.5f, 1.2f));

        add_sphere(scene, Vec3(-1.1f, 0.35f,  1.45f), 0.35f, MAT_METAL,      Vec3(0.95f, 0.72f, 0.32f), Vec3(0.0f), 0.08f);
        add_sphere(scene, Vec3( 1.1f, 0.35f,  1.45f), 0.35f, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.5f);
        add_sphere(scene, Vec3( 0.0f, 0.30f,  1.95f), 0.30f, MAT_LAMBERTIAN, Vec3(0.85f, 0.22f, 0.35f));
        add_sphere(scene, Vec3(-1.2f, 0.45f, -1.85f), 0.45f, MAT_LAMBERTIAN, Vec3(0.22f, 0.78f, 0.68f));
        add_sphere(scene, Vec3( 1.2f, 0.45f, -1.85f), 0.45f, MAT_METAL,      Vec3(0.82f, 0.85f, 0.95f), Vec3(0.0f), 0.22f);

        setup_camera(scene, width, height, yaw_deg, pitch_deg, dist, 3.0f, 70.0f, 3.8f, 11.5f);
    } else if (scene_id == 3u) {
        // Scene 3: Planetary Eclipse (deep space orbital planets + glowing sun + floating moons)
        scene.sky_bottom = Vec3(0.008f, 0.012f, 0.028f);
        scene.sky_top    = Vec3(0.002f, 0.003f, 0.010f);
        scene.look_at    = Vec3(0.0f, 1.2f, 0.0f);
        scene.fov_deg    = 42.0f;

        // Central glowing star
        add_sphere(scene, Vec3(0.0f, 1.35f, 0.0f), 1.05f, MAT_EMISSIVE, Vec3(1.0f), Vec3(14.0f, 7.2f, 1.8f));
        // Secondary blue dwarf companion star
        add_sphere(scene, Vec3(-4.0f, 3.4f, -3.5f), 0.65f, MAT_EMISSIVE, Vec3(1.0f), Vec3(2.5f, 7.5f, 15.0f));

        // Orbiting planets at different heights & materials
        add_sphere(scene, Vec3( 2.4f, 1.15f,  1.1f), 0.62f, MAT_LAMBERTIAN, Vec3(0.24f, 0.56f, 0.88f)); // ocean planet
        add_sphere(scene, Vec3( 3.25f, 1.55f, 1.55f), 0.20f, MAT_LAMBERTIAN, Vec3(0.82f, 0.82f, 0.84f)); // moon
        add_sphere(scene, Vec3(-2.35f, 1.45f, 0.85f), 0.52f, MAT_METAL,      Vec3(0.92f, 0.62f, 0.30f), Vec3(0.0f), 0.14f); // bronze planet
        add_sphere(scene, Vec3( 0.35f, 0.95f, 2.55f), 0.44f, MAT_DIELECTRIC, Vec3(0.92f, 0.98f, 1.00f), Vec3(0.0f), 0.0f, 1.45f); // ice crystal planet
        add_sphere(scene, Vec3(-1.30f, 0.75f,-2.45f), 0.58f, MAT_LAMBERTIAN, Vec3(0.82f, 0.30f, 0.22f)); // mars
        add_sphere(scene, Vec3( 1.90f, 2.15f,-2.10f), 0.48f, MAT_METAL,      Vec3(0.86f, 0.88f, 0.96f), Vec3(0.0f), 0.04f); // chrome planet

        // Asteroid / crystal ring around equator
        for (int i = 0; i < 14; ++i) {
            float ang = (static_cast<float>(i) / 14.0f) * 2.0f * PI_F;
            float rr = 3.55f + 0.35f * sinf(ang * 3.0f);
            float yy = 1.25f + 0.28f * cosf(ang * 2.0f);
            int mt = (i % 3 == 0) ? MAT_DIELECTRIC : ((i % 2 == 0) ? MAT_METAL : MAT_LAMBERTIAN);
            Vec3 col = (mt == MAT_METAL) ? Vec3(0.85f, 0.78f, 0.65f) : Vec3(0.62f, 0.66f, 0.74f);
            add_sphere(scene, Vec3(cosf(ang) * rr, yy, sinf(ang) * rr), 0.14f, mt, col, Vec3(0.0f), 0.12f, 1.5f);
        }

        setup_camera(scene, width, height, yaw_deg, pitch_deg, dist, -25.0f, 65.0f, 4.5f, 12.5f);
    } else if (scene_id == 4u) {
        // Scene 4: Glass & Mirror Prism Gallery (heavy multi-bounce reflections & refractions)
        scene.sky_bottom = Vec3(0.06f, 0.08f, 0.14f);
        scene.sky_top    = Vec3(0.01f, 0.02f, 0.05f);
        scene.look_at    = Vec3(0.0f, 1.05f, 0.0f);
        scene.fov_deg    = 40.0f;

        // Glossy checkered mirror floor
        add_sphere(scene, Vec3(0.0f, -1000.0f, 0.0f), 1000.0f, MAT_METAL, Vec3(0.45f, 0.48f, 0.54f), Vec3(0.0f), 0.05f, 1.5f, 1);

        // Two opposing dramatic spotlights (warm gold vs cool ice-blue)
        add_sphere(scene, Vec3(-3.8f, 3.6f,  2.2f), 0.85f, MAT_EMISSIVE, Vec3(1.0f), Vec3(14.0f, 8.2f, 3.2f));
        add_sphere(scene, Vec3( 3.8f, 3.6f, -2.2f), 0.85f, MAT_EMISSIVE, Vec3(1.0f), Vec3(3.0f, 9.5f, 15.0f));
        add_sphere(scene, Vec3( 0.0f, 4.4f,  0.0f), 0.70f, MAT_EMISSIVE, Vec3(1.0f), Vec3(8.0f, 8.0f, 8.5f));

        // Central hollow glass bubble (outer + inner negative-style / double glass + chrome core)
        add_sphere(scene, Vec3(0.0f, 1.15f, 0.0f), 1.15f, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.52f);
        add_sphere(scene, Vec3(0.0f, 1.15f, 0.0f), 0.42f, MAT_METAL,      Vec3(0.98f, 0.82f, 0.35f), Vec3(0.0f), 0.01f);

        // Ring of alternating chrome mirrors & glass lenses (stresses high max_bounces!)
        for (int i = 0; i < 8; ++i) {
            float ang = (static_cast<float>(i) / 8.0f) * 2.0f * PI_F;
            float r_ring = 2.45f;
            Vec3 pos(cosf(ang) * r_ring, 0.72f, sinf(ang) * r_ring);
            if (i % 2 == 0) {
                add_sphere(scene, pos, 0.72f, MAT_METAL, Vec3(0.95f, 0.96f, 0.99f), Vec3(0.0f), 0.015f);
            } else {
                add_sphere(scene, pos, 0.72f, MAT_DIELECTRIC, Vec3(0.98f, 0.99f, 1.0f), Vec3(0.0f), 0.0f, 1.58f);
            }
        }

        setup_camera(scene, width, height, yaw_deg, pitch_deg, dist, 5.0f, 70.0f, 4.2f, 12.0f);
    } else if (scene_id == 5u) {
        // Scene 5: Material Pyramid (stacked 3D pyramid of gold, chrome, copper, glass & ceramic spheres)
        scene.sky_bottom = Vec3(0.85f, 0.88f, 0.94f);
        scene.sky_top    = Vec3(0.20f, 0.34f, 0.62f);
        scene.look_at    = Vec3(0.0f, 1.15f, 0.0f);
        scene.fov_deg    = 38.0f;

        // Checkerboard ground
        add_sphere(scene, Vec3(0.0f, -1000.0f, 0.0f), 1000.0f, MAT_LAMBERTIAN, Vec3(0.84f, 0.85f, 0.88f), Vec3(0.0f), 0.0f, 1.5f, 1);

        // Studio key light + accent rim light
        add_sphere(scene, Vec3(4.5f, 6.2f, 3.5f), 1.5f, MAT_EMISSIVE, Vec3(1.0f), Vec3(11.0f, 9.8f, 8.2f));
        add_sphere(scene, Vec3(-5.0f, 3.8f, -3.0f), 1.0f, MAT_EMISSIVE, Vec3(1.0f), Vec3(3.5f, 6.5f, 11.0f));

        const float R = 0.56f;
        const float D = R * 2.02f;
        // Layer 0 (3x3 base = 9 spheres)
        for (int gz = -1; gz <= 1; ++gz) {
            for (int gx = -1; gx <= 1; ++gx) {
                int idx = (gz + 1) * 3 + (gx + 1);
                int mt = (idx % 3 == 0) ? MAT_METAL : ((idx % 3 == 1) ? MAT_LAMBERTIAN : MAT_DIELECTRIC);
                Vec3 col = (idx % 4 == 0) ? Vec3(0.92f, 0.72f, 0.30f) :
                           (idx % 4 == 1) ? Vec3(0.82f, 0.25f, 0.22f) :
                           (idx % 4 == 2) ? Vec3(0.22f, 0.58f, 0.84f) : Vec3(0.90f, 0.92f, 0.96f);
                add_sphere(scene, Vec3(gx * D, R, gz * D), R, mt, col, Vec3(0.0f), 0.06f, 1.5f);
            }
        }
        // Layer 1 (2x2 middle = 4 spheres)
        const float y1 = R + R * sqrtf(2.0f);
        const float hD = D * 0.5f;
        add_sphere(scene, Vec3(-hD, y1, -hD), R, MAT_METAL,      Vec3(0.94f, 0.58f, 0.34f), Vec3(0.0f), 0.08f);
        add_sphere(scene, Vec3( hD, y1, -hD), R, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.52f);
        add_sphere(scene, Vec3(-hD, y1,  hD), R, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.52f);
        add_sphere(scene, Vec3( hD, y1,  hD), R, MAT_METAL,      Vec3(0.92f, 0.94f, 0.98f), Vec3(0.0f), 0.03f);

        // Layer 2 (apex = 1 glowing/gold hero crown sphere)
        const float y2 = R + 2.0f * R * sqrtf(2.0f);
        add_sphere(scene, Vec3(0.0f, y2, 0.0f), R, MAT_METAL, Vec3(0.98f, 0.80f, 0.32f), Vec3(0.0f), 0.02f);

        setup_camera(scene, width, height, yaw_deg, pitch_deg, dist, 5.0f, 70.0f, 4.2f, 12.0f);
    } else {
        // Scene 0: Classic Spheres
        scene.sky_bottom = Vec3(0.96f, 0.98f, 1.00f);
        scene.sky_top    = Vec3(0.32f, 0.56f, 0.95f);
        scene.look_at    = Vec3(0.0f, 0.85f, 0.0f);
        scene.fov_deg    = 38.0f;

        add_sphere(scene, Vec3(0.0f, -1000.0f, 0.0f), 1000.0f, MAT_LAMBERTIAN, Vec3(0.85f, 0.86f, 0.88f), Vec3(0.0f), 0.0f, 1.5f, 1);

        add_sphere(scene, Vec3( 0.0f, 1.0f,  0.0f), 1.0f, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.5f);
        add_sphere(scene, Vec3(-2.3f, 1.0f, -0.3f), 1.0f, MAT_LAMBERTIAN, Vec3(0.80f, 0.24f, 0.20f));
        add_sphere(scene, Vec3( 2.3f, 1.0f, -0.3f), 1.0f, MAT_METAL,      Vec3(0.90f, 0.72f, 0.36f), Vec3(0.0f), 0.05f);

        add_sphere(scene, Vec3(5.5f, 7.5f, 3.0f), 1.8f, MAT_EMISSIVE, Vec3(1.0f), Vec3(9.5f, 8.6f, 6.8f));

        Pcg32 rng;
        rng.init(42ULL, 1337ULL);
        for (int i = 0; i < 16; ++i) {
            float angle = (static_cast<float>(i) / 16.0f) * 2.0f * PI_F + 0.15f;
            float rad_ring = (i % 2 == 0) ? 2.55f : 3.75f;
            float r = 0.28f + 0.14f * rng.next_f();
            Vec3 c(cosf(angle) * rad_ring, r, sinf(angle) * rad_ring);

            if (len3(c - Vec3(-2.3f, 1.0f, -0.3f)) < 1.35f) continue;
            if (len3(c - Vec3( 2.3f, 1.0f, -0.3f)) < 1.35f) continue;

            float pick = rng.next_f();
            if (pick < 0.45f) {
                Vec3 col(0.15f + 0.8f * rng.next_f(), 0.15f + 0.8f * rng.next_f(), 0.15f + 0.8f * rng.next_f());
                add_sphere(scene, c, r, MAT_LAMBERTIAN, col);
            } else if (pick < 0.78f) {
                Vec3 col(0.6f + 0.38f * rng.next_f(), 0.6f + 0.38f * rng.next_f(), 0.6f + 0.38f * rng.next_f());
                add_sphere(scene, c, r, MAT_METAL, col, Vec3(0.0f), 0.02f + 0.25f * rng.next_f());
            } else if (pick < 0.90f) {
                add_sphere(scene, c, r, MAT_DIELECTRIC, Vec3(1.0f), Vec3(0.0f), 0.0f, 1.5f);
            } else {
                Vec3 em(2.0f + 5.0f * rng.next_f(), 2.0f + 5.0f * rng.next_f(), 2.0f + 5.0f * rng.next_f());
                add_sphere(scene, c, r, MAT_EMISSIVE, Vec3(1.0f), em);
            }
        }

        setup_camera(scene, width, height, yaw_deg, pitch_deg, dist, 3.0f, 70.0f, 3.8f, 12.0f);
    }
}

HD inline bool hit_sphere(const Sphere& sp, const Ray& r, float t_min, float t_max, float& out_t) {
    Vec3 oc = r.origin - sp.center;
    float a = dot3(r.dir, r.dir);
    float half_b = dot3(oc, r.dir);
    float c = dot3(oc, oc) - sp.radius * sp.radius;
    float disc = half_b * half_b - a * c;
    if (disc < 0.0f) return false;
    float sqrtd = sqrtf(disc);
    float root = (-half_b - sqrtd) / a;
    if (root < t_min || root > t_max) {
        root = (-half_b + sqrtd) / a;
        if (root < t_min || root > t_max) return false;
    }
    out_t = root;
    return true;
}

HD inline Vec3 trace_path(Ray r, const SceneData& scene, int max_bounces, Pcg32& rng, uint32_t& rays_out) {
    Vec3 radiance(0.0f, 0.0f, 0.0f);
    Vec3 throughput(1.0f, 1.0f, 1.0f);

    for (int bounce = 0; bounce < max_bounces; ++bounce) {
        rays_out++;
        float closest_t = 1e20f;
        int hit_idx = -1;

        for (int i = 0; i < scene.count; ++i) {
            float t;
            if (hit_sphere(scene.spheres[i], r, 0.001f, closest_t, t)) {
                closest_t = t;
                hit_idx = i;
            }
        }

        if (hit_idx < 0) {
            Vec3 unit_dir = normalize3(r.dir);
            float t = 0.5f * (unit_dir.y + 1.0f);
            Vec3 sky = scene.sky_bottom * (1.0f - t) + scene.sky_top * t;
            radiance += throughput * sky;
            break;
        }

        const Sphere& sp = scene.spheres[hit_idx];
        Vec3 hit_p = r.at(closest_t);
        Vec3 outward_n = (hit_p - sp.center) / sp.radius;
        bool front_face = dot3(r.dir, outward_n) < 0.0f;
        Vec3 normal = front_face ? outward_n : -outward_n;

        if (sp.mat_type == MAT_EMISSIVE) {
            radiance += throughput * sp.emission;
            break;
        }

        Vec3 albedo = sp.albedo;
        if (sp.checker) {
            float sines = sinf(hit_p.x * 2.2f) * sinf(hit_p.z * 2.2f);
            if (sines < 0.0f) {
                albedo = Vec3(0.14f, 0.16f, 0.20f);
            }
        }

        Vec3 scatter_dir;
        if (sp.mat_type == MAT_LAMBERTIAN) {
            scatter_dir = normal + random_unit_vector(rng);
            if (len_sq(scatter_dir) < 1e-6f) scatter_dir = normal;
            throughput *= albedo;
        } else if (sp.mat_type == MAT_METAL) {
            Vec3 reflected = reflect3(normalize3(r.dir), normal);
            scatter_dir = reflected + random_unit_vector(rng) * sp.fuzz;
            if (dot3(scatter_dir, normal) <= 0.0f) break;
            throughput *= albedo;
        } else { // MAT_DIELECTRIC
            float ref_ratio = front_face ? (1.0f / sp.ior) : sp.ior;
            Vec3 unit_dir = normalize3(r.dir);
            float cos_theta = fminf(dot3(-unit_dir, normal), 1.0f);
            float sin_theta = sqrtf(fmaxf(0.0f, 1.0f - cos_theta * cos_theta));
            bool cannot_refract = ref_ratio * sin_theta > 1.0f;
            if (cannot_refract || schlick(cos_theta, ref_ratio) > rng.next_f()) {
                scatter_dir = reflect3(unit_dir, normal);
            } else {
                scatter_dir = refract3(unit_dir, normal, ref_ratio);
            }
            throughput *= albedo;
        }

        r = Ray(hit_p + scatter_dir * 1e-4f, normalize3(scatter_dir));
    }

    radiance.x = fminf(radiance.x, 8.0f);
    radiance.y = fminf(radiance.y, 8.0f);
    radiance.z = fminf(radiance.z, 8.0f);
    return radiance;
}

HD inline Vec3 tonemap_gamma(const Vec3& c) {
    Vec3 mapped(
        c.x / (1.0f + c.x),
        c.y / (1.0f + c.y),
        c.z / (1.0f + c.z)
    );
    const float inv_gamma = 1.0f / 2.2f;
    return Vec3(
        powf(clamp01(mapped.x), inv_gamma),
        powf(clamp01(mapped.y), inv_gamma),
        powf(clamp01(mapped.z), inv_gamma)
    );
}

} // namespace gpur
