# SIZE / Budgets (S14)

Measured on Linux (local run, Ubuntu container-friendly userspace) with:

```bash
cd rust
bash tests/curl/s14.sh
```

## Measured (this run)

| Metric | Value | Limit | Result |
|---|---:|---:|:---:|
| `libkiko_kernel.so` size | 735464 bytes (719K) | 1500000 bytes | OK |
| Idle RSS (gateway process) | 24400 kB | 65536 kB | OK |
| RSS growth after 1000 `/health` requests | 504 kB | 32768 kB | OK |
| FDs after soak | 4 | 256 | OK |
| Idle threads | 18 | 128 | OK |
| RSS after 20 concurrent streams | 30020 kB | 131072 kB | OK |
| `/health` overhead median | 10.22 ms | 50 ms | OK |

## Notes

- The gateway process includes the Python interpreter + Rust `libkiko_kernel.so` (ctypes).
- The `.so` links to system `libcurl.so.4` (no bundled TLS).
- Budget script: `rust/tests/budget.sh` (prints `BUDGET ... OK/OVER` lines).
- S14 gate also checks: `systemd-analyze verify` (service file), `sh -n` (rc.d), plist `ProgramArguments`.
