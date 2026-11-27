@echo off
setlocal
cd /d "%~dp0"
echo Building standalone engine_cpu.exe with MinGW g++ (OpenMP + Winsock2)...
g++ -O3 -std=c++17 -fopenmp -Iinclude -Ithird_party -Wall -Wextra ^
    src/tcp_server.cpp src/pipeline_cpu.cpp src/pipeline_cuda_stub.cpp ^
    -o engine_cpu.exe -static-libgcc -static-libstdc++ -Wl,-Bstatic -lgomp -lpthread -Wl,-Bdynamic -lws2_32
if %ERRORLEVEL% NEQ 0 (
    echo Build FAILED!
    exit /b %ERRORLEVEL%
)
echo Build SUCCEEDED: engine_cpu.exe
