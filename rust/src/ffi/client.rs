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

#[repr(C)]
pub struct KkRetry {
    pub attempts: u32,
    pub base_delay_ms: u32,
    pub max_delay_ms: u32,
    pub budget_ms: u32,
    pub retry_statuses: *const u16,
    pub n_statuses: usize,
    pub jitter: u8,
    pub ping_interval_ms: u32,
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

fn parse_retry_policy(ptr: *const KkRetry) -> crate::retry::Policy {
    if ptr.is_null() { return crate::retry::Policy { attempts: 1, ..Default::default() }; }
    // SAFETY: caller provided pointer for the duration of the call.
    let r = unsafe { &*ptr };
    let attempts = if r.attempts == 0 { 5 } else { r.attempts };
    let base_delay_ms = if r.base_delay_ms == 0 { 1000 } else { r.base_delay_ms };
    let max_delay_ms = if r.max_delay_ms == 0 { 20000 } else { r.max_delay_ms };
    let budget_ms = if r.budget_ms == 0 { 90000 } else { r.budget_ms };
    let ping_interval_ms = if r.ping_interval_ms == 0 { 10000 } else { r.ping_interval_ms };
    let mut retry_on = vec![408u16,409,425,429,500,502,503,504,529];
    if !r.retry_statuses.is_null() && r.n_statuses > 0 {
        // SAFETY: caller provided pointer/len.
        let sl = unsafe { std::slice::from_raw_parts(r.retry_statuses, r.n_statuses) };
        retry_on = sl.to_vec();
    }
    crate::retry::Policy { attempts, backoff_base_ms: base_delay_ms, backoff_cap_ms: max_delay_ms, budget_ms, jitter: r.jitter != 0, retry_on, ping_interval_ms }
}

fn sleep_with_pings(ms: u64, ping_interval_ms: u64, ping_to: *mut KkReqHandle) -> bool {
    let mut left = ms;
    while left > 0 {
        let slice = std::cmp::min(left, ping_interval_ms.max(1));
        std::thread::sleep(std::time::Duration::from_millis(slice));
        if !ping_to.is_null() {
            // SAFETY: ping_to is a valid KkReqHandle pointer provided by caller.
            let rc = unsafe { req_stream_ping_ptr(ping_to) };
            if rc != KK_OK { return false; }
        }
        left -= slice;
    }
    true
}

/// Upper bound for a Retry-After value (about 115 days); anything larger is clamped, then the call budget decides.
const MAX_RETRY_AFTER_SECS: f64 = 1.0e7;

/// True when waiting `delay_ms` more would pass the call budget (overflow-safe).
fn over_budget(start: std::time::Instant, delay_ms: u64, budget_ms: u32) -> bool {
    let elapsed = start.elapsed().as_millis() as u64;
    elapsed >= budget_ms as u64 || elapsed.saturating_add(delay_ms) > budget_ms as u64
}

fn is_idempotent(method: &str) -> bool {
    matches!(method.to_ascii_uppercase().as_str(), "GET" | "HEAD" | "OPTIONS" | "PUT" | "DELETE")
}

/// Statuses where the upstream did not process the request (rate limit, overloaded, gateway trouble).
/// Only these are retried for a non-idempotent method such as POST; other statuses (408, 409, 500 ...) may
/// mean the work was done or started.
const NOT_PROCESSED: [u16; 5] = [429, 502, 503, 504, 529];

fn status_retryable(method: &str, pol: &crate::retry::Policy, status: u16) -> bool {
    pol.retry_on.contains(&status) && (is_idempotent(method) || NOT_PROCESSED.contains(&status))
}

/// Transport errors worth a retry. For POST only a failed connect (-3: refused, reset, DNS) qualifies: that
/// happened before any request byte was sent. A timeout (-5) or lost connection (-6) after the send leaves
/// the outcome unknown, so a POST is never retried then.
fn error_retryable(method: &str, code: i32) -> bool {
    if is_idempotent(method) { matches!(code, -6..=-3) } else { code == -3 }
}

fn resp_retry_delay_ms(resp: &crate::client::Response, pol: &crate::retry::Policy, attempt: u32) -> u64 {
    let mut delay_ms = crate::retry::backoff_delay_ms(pol, attempt);
    if let Some((_, v)) = (0..resp.header_count()).filter_map(|i| resp.header(i)).find(|(k, _)| k.eq_ignore_ascii_case("retry-after")) {
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_secs_f64();
        if let Some(secs) = crate::retry::parse_retry_after(v, now) {
            // clamp first: a hostile value like 1e300 must not overflow later arithmetic
            if secs > 0.0 { delay_ms = std::cmp::max(delay_ms, (secs.min(MAX_RETRY_AFTER_SECS) * 1000.0) as u64); }
        }
    }
    delay_ms
}

fn make_resp(resp: crate::client::Response) -> *mut KkResp {
    Box::into_raw(Box::new(KkResp { inner: resp, last_line: Vec::new(), last_event_name: String::new(), last_event_data: String::new(), last_event_id: String::new() }))
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_http_send(
    c: *mut KkClient, req: *const KkHttpReq, retry: *const KkRetry, ping_to: *mut KkReqHandle,
    out: *mut *mut KkResp, attempts_out: *mut u32,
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
        let pol = parse_retry_policy(retry);
        let start = std::time::Instant::now();
        let mut used: u32 = 0;
        let mut last_err: Option<(String, i32)> = None;
        for attempt in 0..pol.attempts {
            used = attempt + 1;
            let request = crate::client::Request { method: method.clone(), url: url.clone(), headers: headers.clone(), body: body.clone(), timeout_ms: r.timeout_ms };
            match (*c).inner.send(request) {
                Ok(mut resp) => {
                    let status = resp.status();
                    let retryable = status_retryable(&method, &pol, status);
                    let has_more = attempt + 1 < pol.attempts;
                    if retryable && has_more {
                        let delay_ms = resp_retry_delay_ms(&resp, &pol, attempt);
                        if over_budget(start, delay_ms, pol.budget_ms) {
                            if !attempts_out.is_null() { *attempts_out = used; }
                            *out = make_resp(resp); return KK_OK;
                        }
                        let mut drain = [0u8; 8192];
                        loop { match resp.read(&mut drain) { Ok(0) => break, Ok(_) => continue, Err(_) => break } }
                        if !sleep_with_pings(delay_ms, pol.ping_interval_ms as u64, ping_to) { set_last_error("client closed during retry wait"); if !attempts_out.is_null() { *attempts_out = used; } return KK_ECLOSED; }
                        continue;
                    }
                    if !attempts_out.is_null() { *attempts_out = used; }
                    *out = make_resp(resp); return KK_OK;
                }
                Err((msg, code)) => {
                    last_err = Some((msg, code));
                    let retryable = error_retryable(&method, code) && attempt + 1 < pol.attempts;
                    if !retryable { break; }
                    let delay_ms = crate::retry::backoff_delay_ms(&pol, attempt);
                    if over_budget(start, delay_ms, pol.budget_ms) { break; }
                    if !sleep_with_pings(delay_ms, pol.ping_interval_ms as u64, ping_to) { set_last_error("client closed during retry wait"); if !attempts_out.is_null() { *attempts_out = used; } return KK_ECLOSED; }
                }
            }
        }
        if !attempts_out.is_null() { *attempts_out = used; }
        if let Some((msg, code)) = last_err { set_last_error(msg); return code; }
        -3
    })
}

/// # Safety
/// `r` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_status(r: *const KkResp) -> i32 {
    // SAFETY: valid pointer, checked for null.
    guard(|| unsafe {
        if r.is_null() { return KK_EINVAL; }
        (*r).inner.status() as i32
    })
}

/// # Safety
/// `r` must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_resp_header_count(r: *const KkResp) -> u32 {
    // SAFETY: valid pointer, checked for null.
    guard_or(
        || unsafe {
            if r.is_null() { return 0; }
            (*r).inner.header_count() as u32
        },
        0,
    )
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
