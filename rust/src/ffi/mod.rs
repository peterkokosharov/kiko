// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! C ABI exports for kiko-kernel (S01: identity, last error, panic guard).
//!
//! What and why: this is the only place where Rust meets C/Python. It exposes the small ABI from
//! `include/kiko_kernel.h`. Keeping the unsafe/FFI code here makes the rest of the crate safe Rust.

#![allow(unsafe_code)]

use std::cell::RefCell;
use std::panic::{catch_unwind, AssertUnwindSafe};

// Status codes from kiko_kernel.h. They are plain integers so Python/ctypes can compare them.
const KK_OK: i32 = 0;
const KK_EINVAL: i32 = -1;
const KK_ESMALL: i32 = -8;
const KK_EPANIC: i32 = -99;
const KK_ABI_VERSION: u32 = 1;

thread_local! {
    // Thread-local: each calling thread gets its own last error message.
    // RefCell allows mutable access to the String inside this thread without a Mutex.
    static LAST_ERROR: RefCell<String> = const { RefCell::new(String::new()) };
}

fn set_last_error(msg: impl Into<String>) {
    let msg = msg.into();
    LAST_ERROR.with(|cell| {
        // borrow_mut() gives a mutable reference to the String stored in the RefCell.
        // It is safe here because this is one thread and we do not hold another borrow.
        *cell.borrow_mut() = msg;
    });
}

fn clear_last_error() {
    set_last_error(String::new());
}

/// Run an ABI body and turn panics into KK_EPANIC.
///
/// Idiom: `catch_unwind` catches a panic so it does not cross the `extern "C"` boundary.
/// `AssertUnwindSafe` tells the compiler we accept that a panic may leave state inconsistent;
/// here the only shared state we touch is LAST_ERROR for this thread.
fn guard<F>(f: F) -> i32
where
    F: FnOnce() -> i32,
{
    match catch_unwind(AssertUnwindSafe(f)) {
        // Ok(value) means no panic; value is the i32 the closure returned.
        Ok(v) => v,
        // Err(_) means a panic happened. We convert it to an error code, never unwind into C.
        Err(_) => {
            set_last_error("panic: internal panic");
            KK_EPANIC
        }
    }
}

/// Return the ABI version number.
#[no_mangle]
pub extern "C" fn kk_abi_version() -> u32 {
    KK_ABI_VERSION
}

/// Return a static NUL-terminated crate version string.
///
/// Idiom: the bytes come from a string literal compiled into the binary, so the pointer stays valid forever.
#[no_mangle]
pub extern "C" fn kk_version() -> *const std::os::raw::c_char {
    // b"0.1.0\0" is a byte string literal with a NUL terminator for C.
    static VERSION_C: &[u8] = concat!(env!("CARGO_PKG_VERSION"), "\0").as_bytes();
    VERSION_C.as_ptr().cast()
}

/// Copy the calling thread's last error message into `buf`.
///
/// Returns KK_OK, or KK_ESMALL when `cap < needed` (copies the first `cap` bytes).
///
/// # Safety
/// `buf` must be writable for `cap` bytes (or null). `needed` must be writable for one usize (or null).
#[no_mangle]
pub unsafe extern "C" fn kk_last_error(buf: *mut u8, cap: usize, needed: *mut usize) -> i32 {
    guard(|| {
        let msg = LAST_ERROR.with(|cell| cell.borrow().clone());
        let bytes = msg.as_bytes();
        if !needed.is_null() {
            // SAFETY: caller provided a valid pointer for one usize, per ABI contract.
            unsafe {
                *needed = bytes.len();
            }
        }
        if cap < bytes.len() {
            if !buf.is_null() && cap > 0 {
                // SAFETY: caller provided a writable buffer of at least `cap` bytes.
                unsafe {
                    std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, cap);
                }
            }
            return KK_ESMALL;
        }
        if !buf.is_null() && !bytes.is_empty() {
            // SAFETY: caller provided a writable buffer of at least `bytes.len()` bytes.
            unsafe {
                std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
            }
        }
        KK_OK
    })
}

/// Test hook used by S01 acceptance tests.
///
/// mode 0 -> KK_OK; 1 -> KK_EINVAL; 2 -> panic (must be caught by guard); other -> KK_EINVAL.
#[no_mangle]
pub extern "C" fn kk_selftest(mode: i32) -> i32 {
    guard(|| match mode {
        0 => {
            clear_last_error();
            KK_OK
        }
        1 => {
            set_last_error("selftest: invalid");
            KK_EINVAL
        }
        2 => {
            panic!("selftest panic");
        }
        _ => {
            set_last_error("selftest: invalid");
            KK_EINVAL
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guard_catches_panic() {
        // A panicking closure must become KK_EPANIC, not unwind.
        let rc = guard(|| panic!("boom"));
        assert_eq!(rc, KK_EPANIC);
        let msg = LAST_ERROR.with(|cell| cell.borrow().clone());
        assert!(msg.to_lowercase().contains("panic"));
    }

    #[test]
    fn guard_returns_ok() {
        let rc = guard(|| KK_OK);
        assert_eq!(rc, KK_OK);
    }

    #[test]
    fn last_error_round_trip() {
        set_last_error("hello");
        let mut buf = [0u8; 16];
        let mut needed: usize = 0;
        // SAFETY: buf is a valid writable stack buffer and needed is a valid local pointer.
        let rc = unsafe { kk_last_error(buf.as_mut_ptr(), buf.len(), &mut needed) };
        assert_eq!(rc, KK_OK);
        assert_eq!(needed, 5);
        assert_eq!(&buf[..5], b"hello");
    }
}
