<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# rust/include

`kiko_kernel.h` - the C ABI of `libkiko_kernel` (ABI version 1, about 43 `kk_*` functions). It is THE CONTRACT: the
Rust code in `../src/ffi/` implements exactly these functions and the Python wrapper `../python/kikokernel/_ffi.py`
declares exactly these with ctypes. Changing it needs a plan change (`../docs/PLAN.md` section 14), never a coder
decision. The file is kit-hashed (`../lib-kit/KIT.sha256`).

Use: read it first when you touch `src/ffi/` or `_ffi.py`. Nothing to build or run here; the S01 test
`../tests/py/test_s01_abi.py` checks the built library against it (needs cargo; not verified on this machine).
Red = a symbol in the header is missing in the library or the wrapper: fix the code, not the header.
State: [STATUS.md](STATUS.md).
