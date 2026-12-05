#[repr(C)]
pub struct KkServerOpts {
    pub host: KkStr,
    pub port: u16,
    pub max_connections: u32,
    pub max_body: u64,
    pub max_header_bytes: u32,
    pub idle_timeout_ms: u32,
    pub queue_len: u32,
}

#[repr(C)]
pub struct KkServerStats {
    pub active_connections: u32,
    pub active_requests: u32,
    pub total_requests: u64,
    pub rejected: u64,
}

#[repr(C)]
pub struct KkReqInfo {
    pub method: KkStr,
    pub path: KkStr,
    pub query: KkStr,
    pub body: KkStr,
    pub client_ip: KkStr,
    pub client_port: u16,
    pub header_count: u32,
    pub http_minor: u8,
}

#[repr(C)]
pub struct KkHeader {
    pub name: KkStr,
    pub value: KkStr,
}

pub struct KkServerHandle {
    inner: std::sync::Arc<crate::server::Server>,
}

pub struct KkReqHandle {
    inner: crate::server::Request,
}

unsafe fn kkstr_to_string(s: KkStr) -> String {
    if s.ptr.is_null() || s.len == 0 {
        return String::new();
    }
    // SAFETY: caller provided a valid pointer/len pair for the duration of the call.
    let bytes = unsafe { std::slice::from_raw_parts(s.ptr, s.len) };
    String::from_utf8_lossy(bytes).into_owned()
}

/// # Safety
/// `opts` must be valid or null. `out` must be a valid writable pointer.
#[no_mangle]
pub unsafe extern "C" fn kk_server_start(
    opts: *const KkServerOpts,
    out: *mut *mut KkServerHandle,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if out.is_null() {
            set_last_error("server_start: null out");
            return KK_EINVAL;
        }
        let mut o = crate::server::ServerOpts::default();
        if !opts.is_null() {
            let opts = &*opts;
            o.host = kkstr_to_string(opts.host);
            if opts.port != 0 {
                o.port = opts.port;
            }
            if opts.max_connections != 0 {
                o.max_connections = opts.max_connections;
            }
            if opts.max_body != 0 {
                o.max_body = opts.max_body;
            }
            if opts.max_header_bytes != 0 {
                o.max_header_bytes = opts.max_header_bytes;
            }
            if opts.idle_timeout_ms != 0 {
                o.idle_timeout_ms = opts.idle_timeout_ms;
            }
            if opts.queue_len != 0 {
                o.queue_len = opts.queue_len;
            }
        }
        match crate::server::Server::start(o) {
            Ok(srv) => {
                *out = Box::into_raw(Box::new(KkServerHandle { inner: srv }));
                clear_last_error();
                KK_OK
            }
            Err(e) => {
                set_last_error(format!("server_start: {e}"));
                KK_EIO
            }
        }
    })
}

/// # Safety
/// `srv` must be a valid pointer returned by `kk_server_start` or null.
#[no_mangle]
pub unsafe extern "C" fn kk_server_port(srv: *const KkServerHandle) -> u16 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard_or(
        || unsafe {
            if srv.is_null() {
                return 0;
            }
            (*srv).inner.port()
        },
        0,
    )
}

/// # Safety
/// `srv` and `out` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_server_accept(
    srv: *mut KkServerHandle,
    timeout_ms: i32,
    out: *mut *mut KkReqHandle,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if srv.is_null() || out.is_null() {
            set_last_error("server_accept: null arg");
            return KK_EINVAL;
        }
        let timeout = if timeout_ms < 0 { 0 } else { timeout_ms as u64 };
        match (*srv)
            .inner
            .accept(std::time::Duration::from_millis(timeout))
        {
            crate::server::Pop::Item(req) => {
                *out = Box::into_raw(Box::new(KkReqHandle { inner: *req }));
                KK_OK
            }
            crate::server::Pop::Timeout => KK_TIMEOUT,
            crate::server::Pop::Closed => KK_EOF,
        }
    })
}

/// # Safety
/// `srv` must be a valid pointer.
#[no_mangle]
pub unsafe extern "C" fn kk_server_stop(srv: *mut KkServerHandle, drain_ms: u32) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if srv.is_null() {
            set_last_error("server_stop: null");
            return KK_EINVAL;
        }
        let ok = (*srv)
            .inner
            .stop(std::time::Duration::from_millis(drain_ms as u64));
        if ok { KK_OK } else { KK_TIMEOUT }
    })
}

/// # Safety
/// `srv` and `out` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_server_stats_get(
    srv: *const KkServerHandle,
    out: *mut KkServerStats,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if srv.is_null() || out.is_null() {
            return KK_EINVAL;
        }
        let (ac, ar, tr, rej) = (*srv).inner.stats();
        *out = KkServerStats {
            active_connections: ac,
            active_requests: ar,
            total_requests: tr,
            rejected: rej,
        };
        KK_OK
    })
}

/// # Safety
/// `srv` must be a valid pointer returned by `kk_server_start` or null.
#[no_mangle]
pub unsafe extern "C" fn kk_server_free(srv: *mut KkServerHandle) {
    if srv.is_null() {
        return;
    }
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    let _ = guard(|| unsafe {
        let b = Box::from_raw(srv);
        b.inner.stop(std::time::Duration::from_millis(0));
        KK_OK
    });
}

/// # Safety
/// `req` and `out` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_req_info_get(req: *const KkReqHandle, out: *mut KkReqInfo) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() || out.is_null() {
            set_last_error("req_info_get: null");
            return KK_EINVAL;
        }
        let r = &(*req).inner;
        *out = KkReqInfo {
            method: make_kk_str(&r.method),
            path: make_kk_str(&r.path),
            query: make_kk_str(&r.query),
            body: KkStr {
                ptr: r.body.as_ptr(),
                len: r.body.len(),
            },
            client_ip: make_kk_str(&r.client_ip),
            client_port: r.client_port,
            header_count: r.headers.len() as u32,
            http_minor: r.http_minor,
        };
        KK_OK
    })
}

/// # Safety
/// `req`, `name`, and `value` must be valid pointers.
#[no_mangle]
pub unsafe extern "C" fn kk_req_header(
    req: *const KkReqHandle,
    index: u32,
    name: *mut KkStr,
    value: *mut KkStr,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() || name.is_null() || value.is_null() {
            set_last_error("req_header: null");
            return KK_EINVAL;
        }
        let r = &(*req).inner;
        let Some((n, v)) = r.headers.get(index as usize) else {
            set_last_error("req_header: index out of range");
            return KK_EINVAL;
        };
        *name = make_kk_str(n);
        *value = make_kk_str(v);
        KK_OK
    })
}

/// # Safety
/// Pointers must be valid for the given lengths.
#[no_mangle]
pub unsafe extern "C" fn kk_req_respond(
    req: *mut KkReqHandle,
    status: u16,
    headers: *const KkHeader,
    n_headers: usize,
    body: *const u8,
    body_len: usize,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() {
            set_last_error("req_respond: null req");
            return KK_EINVAL;
        }
        let r = &mut (*req).inner;
        let Some((stream, done, keep_alive)) = r.take_for_response() else {
            set_last_error("req_respond: already answered");
            return KK_ESTATE;
        };
        let mut hdrs: Vec<(String, String)> = Vec::new();
        if !headers.is_null() && n_headers > 0 {
            let hs = std::slice::from_raw_parts(headers, n_headers);
            for h in hs {
                let n = kkstr_to_string(h.name);
                let v = kkstr_to_string(h.value);
                if n.bytes().any(|b| b == b'\r' || b == b'\n')
                    || v.bytes().any(|b| b == b'\r' || b == b'\n')
                {
                    set_last_error("req_respond: header contains CR/LF");
                    return KK_EINVAL;
                }
                hdrs.push((n, v));
            }
        }
        let body_slice = if body.is_null() || body_len == 0 {
            &[][..]
        } else {
            std::slice::from_raw_parts(body, body_len)
        };
        crate::server::http::respond_with_action(stream, status, &hdrs, body_slice, keep_alive, done);
        KK_OK
    })
}

/// # Safety
/// `req` must be a valid pointer or null.
#[no_mangle]
pub unsafe extern "C" fn kk_req_free(req: *mut KkReqHandle) {
    if req.is_null() {
        return;
    }
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    let _ = guard(|| unsafe {
        let mut b = Box::from_raw(req);
        if b.inner.is_streaming() {
            b.inner.abort_stream();
        } else if !b.inner.is_answered() {
            if let Some((stream, done, _keep_alive)) = b.inner.take_for_response() {
                crate::server::http::respond_500(stream, done);
            }
        }
        KK_OK
    });
}

/// # Safety
/// Pointers must be valid for the given lengths.
#[no_mangle]
pub unsafe extern "C" fn kk_req_stream_begin(
    req: *mut KkReqHandle,
    status: u16,
    headers: *const KkHeader,
    n_headers: usize,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() {
            set_last_error("req_stream_begin: null req");
            return KK_EINVAL;
        }
        let r = &mut (*req).inner;
        let mut hdrs: Vec<(String, String)> = Vec::new();
        if !headers.is_null() && n_headers > 0 {
            let hs = std::slice::from_raw_parts(headers, n_headers);
            for h in hs {
                let n = kkstr_to_string(h.name);
                let v = kkstr_to_string(h.value);
                if n.bytes().any(|b| b == b'\r' || b == b'\n') || v.bytes().any(|b| b == b'\r' || b == b'\n') {
                    set_last_error("req_stream_begin: header contains CR/LF");
                    return KK_EINVAL;
                }
                hdrs.push((n, v));
            }
        }
        match r.begin_stream(status, &hdrs) {
            Ok(()) => KK_OK,
            Err(e) => {
                set_last_error(format!("req_stream_begin: {e}"));
                KK_ESTATE
            }
        }
    })
}

/// # Safety
/// `req` must be valid. `data` must point to `len` bytes.
#[no_mangle]
pub unsafe extern "C" fn kk_req_stream_write(req: *mut KkReqHandle, data: *const u8, len: usize) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() {
            set_last_error("req_stream_write: null req");
            return KK_EINVAL;
        }
        let r = &mut (*req).inner;
        let slice = if data.is_null() || len == 0 { &[][..] } else { std::slice::from_raw_parts(data, len) };
        match r.stream_write(slice) {
            Ok(()) => KK_OK,
            Err(_) => {
                set_last_error("req_stream_write: client gone");
                KK_ECLOSED
            }
        }
    })
}

/// # Safety
/// `req` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_req_stream_ping(req: *mut KkReqHandle) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() { return KK_EINVAL; }
        let r = &mut (*req).inner;
        match r.stream_ping() {
            Ok(()) => KK_OK,
            Err(_) => {
                set_last_error("req_stream_ping: client gone");
                KK_ECLOSED
            }
        }
    })
}

/// # Safety
/// `req` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_req_stream_end(req: *mut KkReqHandle) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() { return KK_EINVAL; }
        let r = &mut (*req).inner;
        match r.stream_end() {
            Ok(()) => KK_OK,
            Err(e) => {
                set_last_error(format!("req_stream_end: {e}"));
                KK_ESTATE
            }
        }
    })
}

pub(crate) unsafe fn req_stream_ping_ptr(h: *mut KkReqHandle) -> i32 {
    if h.is_null() { return KK_EINVAL; }
    // SAFETY: caller ensures pointer validity.
    let req = unsafe { &mut *h };
    match req.inner.stream_ping() {
        Ok(()) => KK_OK,
        Err(_) => KK_ECLOSED,
    }
}
