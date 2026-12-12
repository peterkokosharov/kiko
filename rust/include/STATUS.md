<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# STATUS - rust/include

Purpose: the C ABI header of the kernel.
State: done for ABI version 1 (header is the contract, hash-listed in `lib-kit/KIT.sha256`).
Evidence: one file `kiko_kernel.h`; `src/ffi/` has 43 `extern "C"` functions (`grep -c`, from the earlier audit).
Not verified: header vs library symbols (needs cargo and `nm`); header vs `_ffi.py` not re-compared.
Open items: none known. Any change goes through the plan (kit commit).
Last checked: 2026-12-12
