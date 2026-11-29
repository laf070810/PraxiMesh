extern "C" __global__ void solve(const float* a, const float* b, float* out,
                                 int m, int n, int k) {
    constexpr int tile = 16;
    __shared__ float left[tile][tile];
    __shared__ float right[tile][tile];

    const int x = threadIdx.x;
    const int y = threadIdx.y;
    const int row = blockIdx.y * tile + y;
    const int column = blockIdx.x * tile + x;
    float sum = 0.0f;

    for (int start = 0; start < k; start += tile) {
        left[y][x] = (row < m && start + x < k) ? a[row * k + start + x] : 0.0f;
        right[y][x] = (start + y < k && column < n) ? b[(start + y) * n + column] : 0.0f;
        __syncthreads();

        for (int offset = 0; offset < tile && start + offset < k; ++offset) {
            sum += left[y][offset] * right[offset][x];
        }
        __syncthreads();
    }

    if (row < m && column < n) {
        out[row * n + column] = sum;
    }
}
