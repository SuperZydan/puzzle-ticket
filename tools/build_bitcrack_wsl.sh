#!/usr/bin/env bash
# Build cuBitCrack (official brichard19/BitCrack source) inside WSL with a
# CUDA toolkit that supports the RTX 4090 (compute 8.9), CUDA runtime static.
#
# Usage: build_bitcrack_wsl.sh <bitcrack-src-dir> <cuda-home> <out-dir> [compute-cap]
#   e.g. build_bitcrack_wsl.sh /mnt/<drive>/src/BitCrack ~/miniforge3/envs/<env> /mnt/<drive>/tools/BitCrack 89
set -euo pipefail
SRC=$1; CUDA=$2; OUT=$3; CAP=${4:-89}
WORK=$(mktemp -d /tmp/bitcrack-build.XXXX)
cp -r "$SRC"/. "$WORK"/
cd "$WORK"
rm -rf .git

CUDA_LIB="$CUDA/lib"
[ -d "$CUDA/targets/x86_64-linux/lib" ] && CUDA_LIB="$CUDA/targets/x86_64-linux/lib"
echo "nvcc: $("$CUDA/bin/nvcc" --version | tail -1)"
echo "cuda lib: $CUDA_LIB"
ls "$CUDA_LIB" | grep -E '^libcuda(rt_static|devrt)\.a$' || { echo "static cudart/cudadevrt not found"; exit 1; }

# Link the CUDA runtime statically so the binary doesn't need the conda env at run time.
sed -i 's/-lcudadevrt -lcudart/-lcudadevrt -lcudart_static -lrt -lpthread -ldl/' KeyFinder/Makefile
sed -i 's/-lcudadevrt -lcudart/-lcudadevrt -lcudart_static/' CudaKeySearchDevice/Makefile

make BUILD_CUDA=1 COMPUTE_CAP="$CAP" \
  NVCC="$CUDA/bin/nvcc -allow-unsupported-compiler" \
  CUDA_HOME="$CUDA" CUDA_LIB="$CUDA_LIB" CUDA_INCLUDE="$CUDA/include" \
  CXXFLAGS="-O2 -std=c++11" \
  -j1 > build.log 2>&1 || { tail -40 build.log; exit 1; }

mkdir -p "$OUT"
cp bin/cuBitCrack "$OUT/cuBitCrack"
echo "--- ldd"
ldd "$OUT/cuBitCrack" | grep -iE 'cuda|not found' || true
rm -rf "$WORK"
echo "built $OUT/cuBitCrack"
