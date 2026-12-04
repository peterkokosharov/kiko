# libkiko

Small C11 static library for kiko (OpenWrt-friendly). See `../docs/PLAN.md`.

## Build

```bash
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

Status: early L1 skeleton (buf/str + tests). Not feature-complete.
