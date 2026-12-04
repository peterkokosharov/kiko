#[repr(C)]
pub struct KkClientOpts {
    pub connect_timeout_ms: u32,
    pub max_idle: u32,
    pub idle_ttl_ms: u32,
    pub user_agent: KkStr,
    pub ca_bundle: KkStr,
}

#[repr(C)]
pub struct KkHttpReq {
    pub method: KkStr,
    pub url: KkStr,
    pub headers: *const KkHeader,
    pub n_headers: usize,
    pub body: *const u8,
    pub body_len: usize,
    pub timeout_ms: u32,
}

pub struct KkClient {
    inner: crate::client::Client,
}

pub struct KkResp {
    inner: crate::client::Response,
    last_line: Vec<u8>,
    last_event_name: String,
    last_event_data: String,
    last_event_id: String,
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_client_new(opts: *const KkClientOpts, out: *mut *mut KkClient) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if out.is_null() { return KK_EINVAL; }
        let mut user_agent = String::new();
        let mut ca_bundle = String::new();
        let mut connect_timeout_ms = 0u32;
        let mut max_idle = 0u32;
        let mut idle_ttl_ms = 0u32;
        if !opts.is_null() {
            let o = &*opts;
            user_agent = kkstr_to_string(o.user_agent);
            ca_bundle = kkstr_to_string(o.ca_bundle);
            connect_timeout_ms = o.connect_timeout_ms;
            max_idle = o.max_idle;
            idle_ttl_ms = o.idle_ttl_ms;
        }
        *out = Box::into_raw(Box::new(KkClient { inner: crate::client::Client::new(user_agent, ca_bundle, connect_timeout_ms, max_idle, idle_ttl_ms) }));
        KK_OK
    })
}

/// # Safety
/// `c` must be valid or null.
#[no_mangle]
pub unsafe extern "C" fn kk_client_free(c: *mut KkClient) {
    if c.is_null() { return; }
    // SAFETY: pointer came from Box::into_raw.
    let _ = guard(|| unsafe { drop(Box::from_raw(c)); KK_OK });
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_http_send(
    c: *mut KkClient,
    req: *const KkHttpReq,
    _retry: *const std::ffi::c_void,
    _ping_to: *mut std::ffi::c_void,
    out: *mut *mut KkResp,
    attempts: *mut u32,
) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if c.is_null() || req.is_null() || out.is_null() { return KK_EINVAL; }
        let r = &*req;
        let method = kkstr_to_string(r.method);
        let url = kkstr_to_string(r.url);
        let mut headers = Vec::new();
        if !r.headers.is_null() && r.n_headers > 0 {
            let hs = std::slice::from_raw_parts(r.headers, r.n_headers);
            for h in hs { headers.push((kkstr_to_string(h.name), kkstr_to_string(h.value))); }
        }
        let body = if r.body.is_null() || r.body_len == 0 { Vec::new() } else { std::slice::from_raw_parts(r.body, r.body_len).to_vec() };
        let request = crate::client::Request { method, url, headers, body, timeout_ms: r.timeout_ms };
        match (*c).inner.send(request) {
            Ok(resp) => {
                if !attempts.is_null() { *attempts = 1; }
                *out = Box::into_raw(Box::new(KkResp { inner: resp, last_line: Vec::new(), last_event_name: String::new(), last_event_data: String::new(), last_event_id: String::new() }));
                KK_OK
            }
            Err((msg, code)) => {
                set_last_error(msg);
                code
            }
        }
    })
}

/// # Safety
/// `r` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_status(r: *const KkResp) -> i32 {
    if r.is_null() { return KK_EINVAL; }
    // SAFETY: valid pointer.
    unsafe { (*r).inner.status() as i32 }
}

/// # Safety
/// `r` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_header_count(r: *const KkResp) -> u32 {
    if r.is_null() { return 0; }
    // SAFETY: valid pointer.
    unsafe { (*r).inner.header_count() as u32 }
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_header(r: *const KkResp, index: u32, name: *mut KkStr, value: *mut KkStr) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if r.is_null() || name.is_null() || value.is_null() { return KK_EINVAL; }
        let resp = &*r;
        let Some((n, v)) = resp.inner.header(index as usize) else { return KK_EINVAL; };
        *name = make_kk_str(n);
        *value = make_kk_str(v);
        KK_OK
    })
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_read(r: *mut KkResp, buf: *mut u8, cap: usize, got: *mut usize) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if r.is_null() || got.is_null() { return KK_EINVAL; }
        let resp = &mut *r;
        let out = if buf.is_null() || cap == 0 { &mut [][..] } else { std::slice::from_raw_parts_mut(buf, cap) };
        match resp.inner.read(out) {
            Ok(0) => { *got = 0; KK_EOF }
            Ok(n) => { *got = n; KK_OK }
            Err((msg, code, _)) => { set_last_error(msg); *got = 0; code }
        }
    })
}

/// # Safety
/// `r` must be valid or null.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_free(r: *mut KkResp) {
    if r.is_null() { return; }
    // SAFETY: pointer came from Box::into_raw.
    let _ = guard(|| unsafe { drop(Box::from_raw(r)); KK_OK });
}


/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_next_line(r: *mut KkResp, line: *mut KkStr) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if r.is_null() || line.is_null() { return KK_EINVAL; }
        let resp = &mut *r;
        match resp.inner.next_line() {
            Ok(Some(s)) => {
                resp.last_line = s.into_bytes();
                *line = KkStr { ptr: resp.last_line.as_ptr(), len: resp.last_line.len() };
                KK_MORE
            }
            Ok(None) => KK_EOF,
            Err((msg, code)) => { set_last_error(msg); code }
        }
    })
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_next_event(r: *mut KkResp, ev: *mut KkSseEvent) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if r.is_null() || ev.is_null() { return KK_EINVAL; }
        let resp = &mut *r;
        match resp.inner.next_event() {
            Ok(Some(event)) => {
                let has_event = event.event.is_some();
                let has_id = event.id.is_some();
                resp.last_event_name = event.event.unwrap_or_default();
                resp.last_event_data = event.data;
                resp.last_event_id = event.id.unwrap_or_default();
                *ev = KkSseEvent {
                    event: make_kk_str(&resp.last_event_name),
                    has_event: if has_event { 1 } else { 0 },
                    data: make_kk_str(&resp.last_event_data),
                    id: make_kk_str(&resp.last_event_id),
                    has_id: if has_id { 1 } else { 0 },
                };
                KK_MORE
            }
            Ok(None) => KK_EOF,
            Err((msg, code)) => { set_last_error(msg); code }
        }
    })
}
