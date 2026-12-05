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

use crate::events;

// Status codes from kiko_kernel.h. They are plain integers so Python/ctypes can compare them.
const KK_OK: i32 = 0;
const KK_TIMEOUT: i32 = 1;
const KK_EOF: i32 = 2;
const KK_MORE: i32 = 3;
const KK_EINVAL: i32 = -1;
const KK_EIO: i32 = -2;
const KK_ESMALL: i32 = -8;
const KK_ESTATE: i32 = -9;
const KK_ECLOSED: i32 = -10;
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
    guard_or(f, KK_EPANIC)
}

/// Same as `guard` for exports that do not return an i32: `on_panic` is returned when `f` panics.
fn guard_or<T, F>(f: F, on_panic: T) -> T
where
    F: FnOnce() -> T,
{
    match catch_unwind(AssertUnwindSafe(f)) {
        // Ok(value) means no panic; value is what the closure returned.
        Ok(v) => v,
        // Err(_) means a panic happened. We convert it to an error value, never unwind into C.
        Err(_) => {
            set_last_error("panic: internal panic");
            on_panic
        }
    }
}

/// Return the ABI version number.
#[no_mangle]
pub extern "C" fn kk_abi_version() -> u32 {
    guard_or(|| KK_ABI_VERSION, 0)
}

/// Return a static NUL-terminated crate version string.
///
/// Idiom: the bytes come from a string literal compiled into the binary, so the pointer stays valid forever.
#[no_mangle]
pub extern "C" fn kk_version() -> *const std::os::raw::c_char {
    // b"0.1.0\0" is a byte string literal with a NUL terminator for C.
    static VERSION_C: &[u8] = concat!(env!("CARGO_PKG_VERSION"), "\0").as_bytes();
    guard_or(|| VERSION_C.as_ptr().cast(), std::ptr::null())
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

/// C string view (UTF-8 bytes + length), not NUL-terminated.
#[repr(C)]
#[derive(Copy, Clone)]
pub struct KkStr {
    pub ptr: *const u8,
    pub len: usize,
}

/// Event returned by kk_events_next.
#[repr(C)]
pub struct KkEvent {
    pub level: i32,
    pub ts_ms: u64,
    pub target: KkStr,
    pub msg: KkStr,
    pub dropped: u64,
}

thread_local! {
    // Buffers backing the kk_str pointers returned by kk_events_next on this thread.
    static LAST_EVENT_TARGET: RefCell<String> = const { RefCell::new(String::new()) };
    static LAST_EVENT_MSG: RefCell<String> = const { RefCell::new(String::new()) };
}

fn make_kk_str(s: &str) -> KkStr {
    KkStr {
        ptr: s.as_ptr(),
        len: s.len(),
    }
}

/// Set the global kernel log level (1=error .. 4=debug).
#[no_mangle]
pub extern "C" fn kk_set_log_level(level: i32) -> i32 {
    guard(|| match events::set_level(level) {
        Ok(()) => {
            clear_last_error();
            KK_OK
        }
        Err(msg) => {
            set_last_error(msg);
            KK_EINVAL
        }
    })
}

/// Wait for next kernel event. KK_MORE on success, KK_TIMEOUT when no event arrives in time.
///
/// # Safety
/// `ev` must be a valid writable pointer to a `KkEvent` (or null, which returns KK_EINVAL).
#[no_mangle]
pub unsafe extern "C" fn kk_events_next(timeout_ms: i32, ev: *mut KkEvent) -> i32 {
    guard(|| {
        let Some(next) = events::next(timeout_ms) else {
            return KK_TIMEOUT;
        };
        if ev.is_null() {
            set_last_error("events_next: null out pointer");
            return KK_EINVAL;
        }
        // Store strings in thread-locals so returned kk_str pointers remain valid until next call.
        LAST_EVENT_TARGET.with(|cell| *cell.borrow_mut() = next.record.target);
        LAST_EVENT_MSG.with(|cell| *cell.borrow_mut() = next.record.msg);

        let target = LAST_EVENT_TARGET.with(|cell| {
            let b = cell.borrow();
            make_kk_str(b.as_str())
        });
        let msg = LAST_EVENT_MSG.with(|cell| {
            let b = cell.borrow();
            make_kk_str(b.as_str())
        });
        // SAFETY: caller provided a valid writable pointer to KkEvent.
        unsafe {
            *ev = KkEvent {
                level: next.record.level,
                ts_ms: next.record.ts_ms,
                target,
                msg,
                dropped: next.dropped,
            };
        }
        KK_MORE
    })
}

/// Test hook used by S01/S02 acceptance tests.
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
            events::emit(events::KK_LOG_WARN, "selftest", "selftest: invalid");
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

include!("server.rs");
include!("sse.rs");
include!("client.rs");
include!("tokens.rs");
include!("ws.rs");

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
