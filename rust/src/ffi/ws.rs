#[repr(C)]
pub struct KkWsOpts {
    pub max_frame: u32,
    pub max_message: u32,
}

pub struct KkWs {
    inner: crate::ws::Ws,
    done: Option<std::sync::mpsc::Sender<crate::server::ConnAction>>,
    last_msg: Vec<u8>,
}

impl Drop for KkWs {
    fn drop(&mut self) {
        if let Some(done) = self.done.take() {
            let _ = done.send(crate::server::ConnAction::Close);
        }
    }
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_req_ws_accept(req: *mut KkReqHandle, opts: *const KkWsOpts, out: *mut *mut KkWs) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if req.is_null() || out.is_null() { return KK_EINVAL; }
        let r = &mut *req;
        let mut wopts = crate::ws::WsOpts::default();
        if !opts.is_null() {
            let o = &*opts;
            if o.max_frame != 0 { wopts.max_frame = o.max_frame as usize; }
            if o.max_message != 0 { wopts.max_message = o.max_message as usize; }
        }
        match r.inner.ws_accept() {
            Ok(stream) => {
                let done = r.inner.take_done_for_ws();
                *out = Box::into_raw(Box::new(KkWs { inner: crate::ws::Ws::new(stream, wopts), done, last_msg: Vec::new() }));
                KK_OK
            }
            Err(e) => {
                set_last_error(format!("ws accept: {e}"));
                KK_EINVAL
            }
        }
    })
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_ws_recv(ws: *mut KkWs, timeout_ms: i32, kind: *mut i32, msg: *mut KkStr) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if ws.is_null() || kind.is_null() || msg.is_null() { return KK_EINVAL; }
        let w = &mut *ws;
        match w.inner.recv(timeout_ms) {
            Ok(crate::ws::Recv::Msg { kind: k, data }) => {
                w.last_msg = data;
                *kind = k;
                *msg = KkStr { ptr: w.last_msg.as_ptr(), len: w.last_msg.len() };
                KK_MORE
            }
            Ok(crate::ws::Recv::Timeout) => KK_TIMEOUT,
            Ok(crate::ws::Recv::Closed) => KK_EOF,
            Err(e) => { set_last_error(format!("ws recv: {e}")); -6 /* KK_ELOST */ }
        }
    })
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_ws_send(ws: *mut KkWs, kind: i32, data: *const u8, len: usize) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if ws.is_null() { return KK_EINVAL; }
        let w = &mut *ws;
        let bytes = if data.is_null() || len == 0 { &[][..] } else { std::slice::from_raw_parts(data, len) };
        match w.inner.send_msg(kind, bytes) {
            Ok(()) => KK_OK,
            Err(_) => KK_ECLOSED,
        }
    })
}

/// # Safety
/// pointers must be valid.
#[no_mangle]
pub unsafe extern "C" fn kk_ws_close(ws: *mut KkWs, code: u16, reason: KkStr) -> i32 {
    // SAFETY: raw pointers are checked for null; access follows the C ABI contract.
    guard(|| unsafe {
        if ws.is_null() { return KK_EINVAL; }
        let w = &mut *ws;
        let reason_s = kkstr_to_string(reason);
        let _ = w.inner.send_close(code, &reason_s);
        KK_OK
    })
}

/// # Safety
/// `ws` must be valid or null.
#[no_mangle]
pub unsafe extern "C" fn kk_ws_free(ws: *mut KkWs) {
    if ws.is_null() { return; }
    // SAFETY: pointer came from Box::into_raw.
    let _ = guard(|| unsafe { drop(Box::from_raw(ws)); KK_OK });
}
