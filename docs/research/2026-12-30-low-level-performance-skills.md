# Research: skills for low-level and performance-sensitive projects

- Date: 2026-12-30
- Claim: A focused combination of low-level C/C++ build/debug skills, CPU
  profiling, and CUDA profiling can improve media.cpp development, but no
  single discovered skill should be installed wholesale without scope,
  license, and tool-execution review.
- Principles: P1, P3, P4, P5
- Goals: G3, G4
- Threshold: adopt a focused external source only when it has a clear license,
  pinned source, relevant workflow, and a manageable payload; adapt or build a
  Longred skill when the source is too broad, GPU-specific, or lacks evidence.
- Method:
  - inspect the current `longred-forge` noarch repodata for C++/CMake/CUDA/
    profiling packages;
  - inspect `skills.sh` leaderboard and search results;
  - inspect upstream repositories and their README/skill descriptions;
  - compare coverage against media.cpp C++23, C ABI, CMake, CUDA, Vulkan, GGUF,
    and benchmark requirements.

## Evidence

- The current `longred-forge` channel contains general architecture, debugging,
  code-review, CI, and security skills, but no dedicated CMake, C++, CUDA,
  Vulkan, or profiling package.
- `mohitmishra786/low-level-dev-skills` has a focused C/C++ toolchain bundle
  covering CMake, compilers, debuggers, profilers, sanitizers, binary analysis,
  CUDA, GPU profiling, and HPC. It is MIT licensed and has repository CI, but
  its breadth requires selecting a small subset rather than importing all
  skills.
- `intel/skills` is Apache-2.0, official, and has explicit validation and
  evaluation workflows. Its CPU performance patterns are useful for Intel
  targets, but the repository is primarily Intel-platform focused and does not
  cover media.cpp's NVIDIA CUDA/Vulkan path as a complete solution.
- `NVlabs/kda` is Apache-2.0 and directly addresses agent-driven CUDA kernel
  optimization with baseline, accuracy targets, isolated judging, profiling,
  and real-workload verification. It is highly relevant to CUDA kernels but is
  a heavy NVIDIA/kernel workflow, not a general C++ or media pipeline skill.
- `aktor-lab/cuda-xray` contains a detailed, measurement-first CUDA/SASS/PTX,
  Nsight, ABBA, and differential-correctness workflow. Its repository license
  is listed as `Other` and it ships executable tooling, so it requires a
  license/security review before packaging.
- `ZJtoast/kernel-profiler-skill` has a useful Nsight Compute workflow and
  report templates, but has very low visible adoption and no clear top-level
  license in the repository view; it is a candidate for manual review, not a
  trusted dependency.
- The skills.sh leaderboard is dominated by general workflow and web skills;
  popularity there does not establish suitability for C++/CUDA correctness or
  performance claims.

## Decision

Use the existing general skills immediately. Adapt a narrow low-level bundle
for media.cpp from the MIT source, prioritizing `cmake`, compiler/toolchain,
`linux-perf`, `gdb`/`lldb`, `sanitizers`, `static-analysis`, `cpp-hpc-
optimization`, and `cuda-profiling`. Keep CUDA kernel optimization as a
separate optional lane based on KDA or a Longred-owned skill; do not install
KDA or CUDA X-Ray into every C++ project.

A future Longred low-level skill should add the missing media.cpp-specific
contracts: C++23/C ABI, CMake target ownership, ggml/GGUF, CUDA and Vulkan
backend verification, CPU/GPU parity, benchmark baselines, peak-memory
measurement, and release/RPATH checks. It should be an ordinary noarch
`agent-skill-*` package installed only in the Agent environment.

**Verdict:** adapt
