#include <cuda_runtime.h>
#include <cstdio>
#include <cstdlib>

using Count = unsigned long long;

__global__ void squares(Count first, Count last, Count* total) {
    Count value = 0;
    for (Count i = first + threadIdx.x; i <= last; i += blockDim.x)
        value += i * i;
    atomicAdd(total, value);
}

void check(cudaError_t status) {
    if (status != cudaSuccess) {
        std::fprintf(stderr, "CUDA: %s\n", cudaGetErrorString(status));
        std::exit(1);
    }
}

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    const Count first = std::strtoull(argv[1], nullptr, 10);
    const Count last = std::strtoull(argv[2], nullptr, 10);
    if (!first || first > last || last > 2000000) return 2;
    Count* output;
    check(cudaMalloc(&output, sizeof(Count)));
    check(cudaMemset(output, 0, sizeof(Count)));
    squares<<<1, 128>>>(first, last, output);
    check(cudaGetLastError());
    Count total;
    check(cudaMemcpy(&total, output, sizeof(Count), cudaMemcpyDeviceToHost));
    check(cudaFree(output));
    std::printf("%llu\n", total);
    return 0;
}
