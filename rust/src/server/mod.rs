// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! HTTP/1.1 server for the kernel (S03/S04).
//!
//! What and why: Python needs a small HTTP server for the gateway. This module accepts TCP
//! connections, parses requests, and hands them to Python through the C ABI. Python responds
//! through the ABI; unanswered requests get a 500.

mod http;

use std::collections::VecDeque;
use std::io::Write;
use std::net::{TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::Duration;

pub struct Server {
    port: u16,
    stop: Arc<AtomicBool>,
    queue: Arc<Queue>,
    listener: Mutex<Option<TcpListener>>,
    accept_thread: Mutex<Option<thread::JoinHandle<()>>>,
    stats: Arc<Stats>,
}

struct QueueState {
    items: VecDeque<Box<Request>>,
    closed: bool,
}

struct Queue {
    state: Mutex<QueueState>,
    cv: Condvar,
    max: usize,
}

impl Queue {
    fn new(max: usize) -> Self {
        Self {
            state: Mutex::new(QueueState {
                items: VecDeque::new(),
                closed: false,
            }),
            cv: Condvar::new(),
            max,
        }
    }

    fn push(&self, req: Box<Request>) -> Result<(), Box<Request>> {
        let mut st = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if st.closed || st.items.len() >= self.max {
            return Err(req);
        }
        st.items.push_back(req);
        self.cv.notify_one();
        Ok(())
    }

    fn pop(&self, timeout: Duration) -> Pop {
        let mut st = self.state.lock().unwrap_or_else(|e| e.into_inner());
        let deadline = std::time::Instant::now() + timeout;
        loop {
            if let Some(req) = st.items.pop_front() {
                return Pop::Item(req);
            }
            if st.closed {
                return Pop::Closed;
            }
            let now = std::time::Instant::now();
            if now >= deadline {
                return Pop::Timeout;
            }
            let rem = deadline.saturating_duration_since(now);
            let (g, _) = self
                .cv
                .wait_timeout(st, rem)
                .unwrap_or_else(|e| e.into_inner());
            st = g;
        }
    }

    fn close(&self) {
        let mut st = self.state.lock().unwrap_or_else(|e| e.into_inner());
        st.closed = true;
        self.cv.notify_all();
    }
}

pub enum Pop {
    Item(Box<Request>),
    Timeout,
    Closed,
}

#[derive(Clone, Debug)]
pub struct Stats {
    pub active_connections: Arc<AtomicU32>,
    pub active_requests: Arc<AtomicU32>,
    pub total_requests: Arc<AtomicU64>,
    pub rejected: Arc<AtomicU64>,
}

impl Default for Stats {
    fn default() -> Self {
        Self {
            active_connections: Arc::new(AtomicU32::new(0)),
            active_requests: Arc::new(AtomicU32::new(0)),
            total_requests: Arc::new(AtomicU64::new(0)),
            rejected: Arc::new(AtomicU64::new(0)),
        }
    }
}

pub enum ConnAction {
    KeepAlive(TcpStream),
    Close,
}

pub struct Request {
    pub method: String,
    pub path: String,
    pub query: String,
    pub body: Vec<u8>,
    pub client_ip: String,
    pub client_port: u16,
    pub headers: Vec<(String, String)>,
    pub http_minor: u8,
    answered: bool,
    stream: Option<TcpStream>,
    done: Option<mpsc::Sender<ConnAction>>,
    pub keep_alive: bool,
}

impl Request {
    pub fn take_for_response(&mut self) -> Option<(TcpStream, mpsc::Sender<ConnAction>, bool)> {
        if self.answered {
            return None;
        }
        self.answered = true;
        match (self.stream.take(), self.done.take()) {
            (Some(s), Some(d)) => Some((s, d, self.keep_alive)),
            _ => None,
        }
    }

    pub fn is_answered(&self) -> bool {
        self.answered
    }
}

pub struct ServerOpts {
    pub host: String,
    pub port: u16,
    pub max_connections: u32,
    pub max_body: u64,
    pub max_header_bytes: u32,
    pub idle_timeout_ms: u32,
    pub queue_len: u32,
}

impl Default for ServerOpts {
    fn default() -> Self {
        Self {
            host: "127.0.0.1".to_string(),
            port: 0,
            max_connections: 64,
            max_body: 32 * 1024 * 1024,
            max_header_bytes: 64 * 1024,
            idle_timeout_ms: 300_000,
            queue_len: 128,
        }
    }
}

impl Server {
    pub fn start(opts: ServerOpts) -> std::io::Result<Arc<Self>> {
        let host = if opts.host.is_empty() {
            "127.0.0.1".to_string()
        } else {
            opts.host.clone()
        };
        let listener = TcpListener::bind((host.as_str(), opts.port))?;
        let port = listener.local_addr()?.port();
        listener.set_nonblocking(true)?;
        let queue = Arc::new(Queue::new(opts.queue_len.max(1) as usize));
        let stats = Arc::new(Stats::default());
        let srv = Arc::new(Self {
            port,
            stop: Arc::new(AtomicBool::new(false)),
            queue: queue.clone(),
            listener: Mutex::new(Some(listener)),
            accept_thread: Mutex::new(None),
            stats: stats.clone(),
        });
        let srv2 = srv.clone();
        let max_header = opts.max_header_bytes.max(1) as usize;
        let max_body = opts.max_body as usize;
        let max_conn = opts.max_connections.max(1);
        let idle = Duration::from_millis(opts.idle_timeout_ms.max(1) as u64);
        let cfg = ConnCfg {
            max_header,
            max_body,
            max_conn,
            idle,
        };
        let ctx = ConnCtx {
            queue: queue.clone(),
            stop: srv2.stop.clone(),
            stats: stats.clone(),
            cfg,
        };
        let handle = thread::Builder::new()
            .name("kk-accept".to_string())
            .spawn(move || accept_loop(srv2, ctx))
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::Other, e))?;
        *srv.accept_thread.lock().unwrap_or_else(|e| e.into_inner()) = Some(handle);
        Ok(srv)
    }

    pub fn port(&self) -> u16 {
        self.port
    }

    pub fn accept(&self, timeout: Duration) -> Pop {
        self.queue.pop(timeout)
    }

    pub fn stop(&self, _drain: Duration) {
        self.stop.store(true, Ordering::SeqCst);
        let _ = self
            .listener
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take();
        self.queue.close();
        if let Some(h) = self
            .accept_thread
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take()
        {
            let _ = h.join();
        }
    }

    pub fn stats(&self) -> (u32, u32, u64, u64) {
        (
            self.stats.active_connections.load(Ordering::SeqCst),
            self.stats.active_requests.load(Ordering::SeqCst),
            self.stats.total_requests.load(Ordering::SeqCst),
            self.stats.rejected.load(Ordering::SeqCst),
        )
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        let _ = self
            .listener
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take();
        self.queue.close();
    }
}

#[derive(Clone, Copy)]
struct ConnCfg {
    max_header: usize,
    max_body: usize,
    max_conn: u32,
    idle: Duration,
}

struct ConnCtx {
    queue: Arc<Queue>,
    stop: Arc<AtomicBool>,
    stats: Arc<Stats>,
    cfg: ConnCfg,
}

fn accept_loop(srv: Arc<Server>, ctx: ConnCtx) {
    loop {
        if srv.stop.load(Ordering::SeqCst) {
            break;
        }
        let listener = srv.listener.lock().unwrap_or_else(|e| e.into_inner());
        let Some(ls) = listener.as_ref() else { break };
        match ls.accept() {
            Ok((stream, addr)) => {
                drop(listener);
                let active = ctx.stats.active_connections.load(Ordering::SeqCst);
                if active >= ctx.cfg.max_conn {
                    ctx.stats.rejected.fetch_add(1, Ordering::SeqCst);
                    let _ = stream.set_nonblocking(false);
                    respond_simple(stream, 503, "server busy", false);
                    continue;
                }
                let c = ConnCtx {
                    queue: ctx.queue.clone(),
                    stop: ctx.stop.clone(),
                    stats: ctx.stats.clone(),
                    cfg: ctx.cfg,
                };
                let _ = thread::Builder::new()
                    .name("kk-conn".to_string())
                    .stack_size(256 * 1024)
                    .spawn(move || handle_conn(stream, addr, c));
            }
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                drop(listener);
                thread::sleep(Duration::from_millis(10));
            }
            Err(_) => {
                drop(listener);
                if srv.stop.load(Ordering::SeqCst) {
                    break;
                }
                thread::sleep(Duration::from_millis(10));
            }
        }
    }
}

fn handle_conn(mut stream: TcpStream, addr: std::net::SocketAddr, ctx: ConnCtx) {
    ctx.stats.active_connections.fetch_add(1, Ordering::SeqCst);
    let _ = stream.set_nonblocking(false);
    let _ = stream.set_nodelay(true);
    let _ = stream.set_read_timeout(Some(ctx.cfg.idle.min(Duration::from_secs(30))));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(60)));
    loop {
        if ctx.stop.load(Ordering::SeqCst) {
            break;
        }
        let parsed = match http::read_request(&mut stream, ctx.cfg.max_header, ctx.cfg.max_body) {
            Ok(r) => r,
            Err(resp) => {
                ctx.stats.rejected.fetch_add(1, Ordering::SeqCst);
                let _ = stream.write_all(resp.as_bytes());
                let _ = stream.flush();
                break;
            }
        };
        match handle_one(stream, &addr, &ctx, parsed) {
            Some(s) => stream = s,
            None => break,
        }
    }
    ctx.stats.active_connections.fetch_sub(1, Ordering::SeqCst);
}

fn handle_one(
    stream: TcpStream,
    addr: &std::net::SocketAddr,
    ctx: &ConnCtx,
    parsed: http::Parsed,
) -> Option<TcpStream> {
    let keep_alive = match parsed.http_minor {
        0 => header_eq(&parsed.headers, "connection", "keep-alive"),
        _ => !header_eq(&parsed.headers, "connection", "close"),
    };
    let (tx, rx) = mpsc::channel::<ConnAction>();
    let req = Box::new(Request {
        method: parsed.method,
        path: parsed.path,
        query: parsed.query,
        body: parsed.body,
        client_ip: addr.ip().to_string(),
        client_port: addr.port(),
        headers: parsed.headers,
        http_minor: parsed.http_minor,
        answered: false,
        stream: Some(stream),
        done: Some(tx),
        keep_alive,
    });
    ctx.stats.total_requests.fetch_add(1, Ordering::SeqCst);
    ctx.stats.active_requests.fetch_add(1, Ordering::SeqCst);
    if let Err(mut r) = ctx.queue.push(req) {
        ctx.stats.rejected.fetch_add(1, Ordering::SeqCst);
        if let Some((s, done, _k)) = r.take_for_response() {
            respond_with_action(s, 503, &[], b"{\"type\":\"error\",\"error\":{\"type\":\"api_error\",\"message\":\"server busy\"}}", false, done);
        }
        ctx.stats.active_requests.fetch_sub(1, Ordering::SeqCst);
        return None;
    }
    match rx.recv_timeout(Duration::from_secs(300)) {
        Ok(ConnAction::KeepAlive(s)) => {
            ctx.stats.active_requests.fetch_sub(1, Ordering::SeqCst);
            let _ = s.set_read_timeout(Some(ctx.cfg.idle));
            Some(s)
        }
        Ok(ConnAction::Close) | Err(_) => {
            ctx.stats.active_requests.fetch_sub(1, Ordering::SeqCst);
            None
        }
    }
}

fn header_eq(headers: &[(String, String)], name: &str, value: &str) -> bool {
    headers
        .iter()
        .any(|(k, v)| k.eq_ignore_ascii_case(name) && v.eq_ignore_ascii_case(value))
}

pub fn respond_with_action(
    mut stream: TcpStream,
    status: u16,
    headers: &[(String, String)],
    body: &[u8],
    keep_alive: bool,
    done: mpsc::Sender<ConnAction>,
) {
    let reason = http::reason(status);
    let mut out = Vec::with_capacity(128 + body.len());
    let _ = write!(out, "HTTP/1.1 {} {}\r\n", status, reason);
    let mut has_content_length = false;
    let mut has_connection = false;
    for (k, v) in headers {
        if k.eq_ignore_ascii_case("content-length") {
            has_content_length = true;
        }
        if k.eq_ignore_ascii_case("connection") {
            has_connection = true;
        }
        let _ = write!(out, "{}: {}\r\n", k, v);
    }
    if !has_content_length {
        let _ = write!(out, "Content-Length: {}\r\n", body.len());
    }
    if !has_connection {
        let conn = if keep_alive { "keep-alive" } else { "close" };
        let _ = write!(out, "Connection: {}\r\n", conn);
    }
    let _ = write!(out, "\r\n");
    out.extend_from_slice(body);
    let write_ok = stream.write_all(&out).and_then(|_| stream.flush()).is_ok();
    if keep_alive && write_ok {
        let _ = done.send(ConnAction::KeepAlive(stream));
    } else {
        let _ = done.send(ConnAction::Close);
    }
}

pub fn respond_500(stream: TcpStream, done: mpsc::Sender<ConnAction>) {
    let body = b"{\"type\":\"error\",\"error\":{\"type\":\"api_error\",\"message\":\"internal server error\"}}";
    respond_with_action(stream, 500, &[], body, false, done);
}

fn respond_on_raw(
    mut stream: TcpStream,
    status: u16,
    headers: &[(String, String)],
    body: &[u8],
    keep_alive: bool,
) {
    let reason = http::reason(status);
    let mut out = Vec::with_capacity(128 + body.len());
    let _ = write!(out, "HTTP/1.1 {} {}\r\n", status, reason);
    let mut has_content_length = false;
    let mut has_connection = false;
    for (k, v) in headers {
        if k.eq_ignore_ascii_case("content-length") {
            has_content_length = true;
        }
        if k.eq_ignore_ascii_case("connection") {
            has_connection = true;
        }
        let _ = write!(out, "{}: {}\r\n", k, v);
    }
    if !has_content_length {
        let _ = write!(out, "Content-Length: {}\r\n", body.len());
    }
    if !has_connection {
        let conn = if keep_alive { "keep-alive" } else { "close" };
        let _ = write!(out, "Connection: {}\r\n", conn);
    }
    let _ = write!(out, "\r\n");
    out.extend_from_slice(body);
    let _ = stream.write_all(&out);
    let _ = stream.flush();
}

fn respond_simple(stream: TcpStream, status: u16, msg: &str, keep_alive: bool) {
    let body = format!(
        "{{\"type\":\"error\",\"error\":{{\"type\":\"api_error\",\"message\":\"{}\"}}}}",
        msg
    );
    respond_on_raw(stream, status, &[], body.as_bytes(), keep_alive);
}
