#[repr(C)]
pub struct KkSseEvent {
    pub event: KkStr,
    pub has_event: u8,
    pub data: KkStr,
    pub id: KkStr,
    pub has_id: u8,
}

pub struct KkSseParser {
    inner: crate::sse::Parser,
    last_event: String,
    last_data: String,
    last_id: String,
}

fn write_sse_event(parser: &mut KkSseParser, ev: crate::sse::Event, out: *mut KkSseEvent) {
    let has_event = ev.event.is_some();
    let has_id = ev.id.is_some();
    parser.last_event = ev.event.unwrap_or_default();
    parser.last_data = ev.data;
    parser.last_id = ev.id.unwrap_or_default();
    // SAFETY: caller provided valid out pointer.
    unsafe {
        *out = KkSseEvent {
            event: make_kk_str(&parser.last_event),
            has_event: if has_event { 1 } else { 0 },
            data: make_kk_str(&parser.last_data),
            id: make_kk_str(&parser.last_id),
            has_id: if has_id { 1 } else { 0 },
        };
    }
}

/// # Safety
/// `buf` may be null if cap is 0. `needed` may be null.
#[no_mangle]
pub unsafe extern "C" fn kk_sse_encode(
    event: KkStr,
    data: KkStr,
    buf: *mut u8,
    cap: usize,
    needed: *mut usize,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        let ev = if event.ptr.is_null() || event.len == 0 {
            String::new()
        } else {
            String::from_utf8_lossy(std::slice::from_raw_parts(event.ptr, event.len)).into_owned()
        };
        let da = if data.ptr.is_null() || data.len == 0 {
            String::new()
        } else {
            String::from_utf8_lossy(std::slice::from_raw_parts(data.ptr, data.len)).into_owned()
        };
        let bytes = crate::sse::encode(&ev, &da);
        if !needed.is_null() {
            *needed = bytes.len();
        }
        if cap < bytes.len() {
            if !buf.is_null() && cap > 0 {
                std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, cap);
            }
            return KK_ESMALL;
        }
        if !buf.is_null() && !bytes.is_empty() {
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        }
        KK_OK
    })
}

/// # Safety
/// `out` must be a valid writable pointer.
#[no_mangle]
pub unsafe extern "C" fn kk_sse_parser_new(out: *mut *mut KkSseParser) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if out.is_null() {
            return KK_EINVAL;
        }
        *out = Box::into_raw(Box::new(KkSseParser {
            inner: crate::sse::Parser::new(),
            last_event: String::new(),
            last_data: String::new(),
            last_id: String::new(),
        }));
        KK_OK
    })
}

/// # Safety
/// `p` and `ev` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_sse_parser_feed(p: *mut KkSseParser, line: KkStr, ev: *mut KkSseEvent) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if p.is_null() || ev.is_null() {
            return KK_EINVAL;
        }
        let parser = &mut *p;
        let line_s = if line.ptr.is_null() || line.len == 0 {
            String::new()
        } else {
            String::from_utf8_lossy(std::slice::from_raw_parts(line.ptr, line.len)).into_owned()
        };
        match parser.inner.feed(&line_s) {
            Some(event) => {
                write_sse_event(parser, event, ev);
                KK_MORE
            }
            None => KK_OK,
        }
    })
}

/// # Safety
/// `p` and `ev` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_sse_parser_finish(p: *mut KkSseParser, ev: *mut KkSseEvent) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if p.is_null() || ev.is_null() {
            return KK_EINVAL;
        }
        let parser = &mut *p;
        match parser.inner.finish() {
            Some(event) => {
                write_sse_event(parser, event, ev);
                KK_MORE
            }
            None => KK_OK,
        }
    })
}

/// # Safety
/// `p` must be a valid pointer or null.
#[no_mangle]
pub unsafe extern "C" fn kk_sse_parser_free(p: *mut KkSseParser) {
    if p.is_null() {
        return;
    }
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    let _ = guard(|| unsafe {
        drop(Box::from_raw(p));
        KK_OK
    });
}
