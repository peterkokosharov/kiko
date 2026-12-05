/// # Safety
/// `text` must be a valid kk_str.
#[no_mangle]
pub unsafe extern "C" fn kk_tokens_estimate_text(text: KkStr) -> u64 {
    guard_or(
        || {
            // bytes, not str: the caller's data is not guaranteed to be UTF-8
            let b = if text.ptr.is_null() || text.len == 0 {
                &[][..]
            } else {
                // SAFETY: valid pointer/len by the C ABI contract.
                unsafe { std::slice::from_raw_parts(text.ptr, text.len) }
            };
            crate::tokens::estimate_bytes(b)
        },
        0,
    )
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_tokens_estimate_messages(json_body: KkStr, out: *mut u64) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if out.is_null() { return KK_EINVAL; }
        let bytes = if json_body.ptr.is_null() || json_body.len == 0 {
            b"{}".as_slice()
        } else {
            std::slice::from_raw_parts(json_body.ptr, json_body.len)
        };
        let val: serde_json::Value = match serde_json::from_slice(bytes) {
            Ok(v) => v,
            Err(_) => { set_last_error("tokens: invalid json"); return KK_EINVAL; }
        };
        match crate::tokens::estimate_messages(&val) {
            Ok(n) => { *out = n; KK_OK }
            Err(msg) => { set_last_error(msg); KK_EINVAL }
        }
    })
}
