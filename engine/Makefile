CXX      ?= g++
NVCC     ?= nvcc
ARCH     ?= sm_75
CXXFLAGS := -O3 -std=c++17 -fopenmp -Iinclude -Ithird_party -Wall -Wextra

.PHONY: cpu cuda clean

cpu: engine_cpu

engine_cpu: src/tcp_server.cpp src/pipeline_cpu.cpp src/pipeline_cuda_stub.cpp include/protocol.h include/math_scene.h include/pipeline.h
	$(CXX) $(CXXFLAGS) src/tcp_server.cpp src/pipeline_cpu.cpp src/pipeline_cuda_stub.cpp -o engine_cpu -pthread

cuda: engine_cuda

engine_cuda: src/tcp_server.cpp src/pipeline_cpu.cpp src/pipeline_cuda.cu include/protocol.h include/math_scene.h include/pipeline.h
	$(NVCC) -O3 -std=c++17 -DUSE_CUDA -arch=$(ARCH) -Iinclude -Ithird_party -Xcompiler "-O3 -fopenmp" \
		src/tcp_server.cpp src/pipeline_cpu.cpp src/pipeline_cuda.cu -o engine_cuda

clean:
	rm -f engine_cpu engine_cuda engine_cpu.exe engine_cuda.exe
