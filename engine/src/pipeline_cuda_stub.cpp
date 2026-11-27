#include "pipeline.h"

namespace gpur {

bool is_cuda_available(std::string& out_gpu_name) {
    out_gpu_name.clear();
    return false;
}

PipelineResult run_pipeline_cuda(const JobRequestHeader&,
                                 const std::vector<uint8_t>&,
                                 bool) {
    PipelineResult res;
    res.ok = false;
    res.error_msg = "Engine compiled without CUDA support (CPU-only build)";
    return res;
}

} // namespace gpur
