// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

//! HTTP/1.1 server for the kernel (S03/S04).
//!
//! What and why: Python needs a small HTTP server for the gateway. This module accepts TCP
//! connections, parses requests, and hands them to Python through the C ABI. Python responds
//! through the ABI; unanswered requests get a 500.

mod conn;
pub(crate) mod http;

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

pub(crate) struct Queue {
    state: Mutex<QueueState>,
    cv: Condvar,
    max: usize,
}

impl Queue {
    pub(crate) fn new(max: usize) -> Self {
        Self {
            state: Mutex::new(QueueState {
                items: VecDeque::new(),
                closed: false,
            }),
            cv: Condvar::new(),
            max,
        }
    }

    pub(crate) fn push(&self, req: Box<Request>) -> Result<(), Box<Request>> {
        let mut st = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if st.closed || st.items.len() >= self.max {
            return Err(req);
        }
        st.items.push_back(req);
        self.cv.notify_one();
        Ok(())
    }

    pub(crate) fn pop(&self, timeout: Duration) -> Pop {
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

    pub(crate) fn close(&self) {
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
pub(crate) struct Stats {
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
    pub(crate) answered: bool,
    pub(crate) stream: Option<TcpStream>,
    pub(crate) done: Option<mpsc::Sender<ConnAction>>,
    pub keep_alive: bool,
    pub(crate) streaming: bool,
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

    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case(name))
            .map(|(_, v)| v.as_str())
    }

    pub fn is_streaming(&self) -> bool {
        self.streaming
    }

    pub fn abort_stream(&mut self) {
        if self.streaming {
            self.streaming = false;
            if let Some(done) = self.done.take() {
                let _ = done.send(ConnAction::Close);
            }
            self.stream.take();
        }
    }

    pub fn ws_accept(&mut self) -> std::io::Result<TcpStream> {
        let key = self
            .header("sec-websocket-key")
            .unwrap_or("")
            .trim()
            .to_string();
        let version = self
            .header("sec-websocket-version")
            .unwrap_or("")
            .trim()
            .to_string();
        let upgrade = self.header("upgrade").unwrap_or("").to_ascii_lowercase();
        let conn = self.header("connection").unwrap_or("").to_ascii_lowercase();
        let s = self
            .stream
            .as_mut()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotConnected, "no stream"))?;
        if key.is_empty() || !upgrade.contains("websocket") || !conn.contains("upgrade") {
            let resp = b"HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain\r\nContent-Length: 21\r\nConnection: close\r\n\r\nbad websocket upgrade";
            let _ = s.write_all(resp);
            let _ = s.flush();
            self.answered = true;
            self.keep_alive = false;
            if let Some(done) = self.done.take() {
                let _ = done.send(ConnAction::Close);
            }
            self.stream.take();
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidInput,
                "bad websocket upgrade",
            ));
        }
        if version != "13" {
            let resp = b"HTTP/1.1 426 Upgrade Required\r\nContent-Type: text/plain\r\nContent-Length: 16\r\nConnection: close\r\nSec-WebSocket-Version: 13\r\n\r\nupgrade required";
            let _ = s.write_all(resp);
            let _ = s.flush();
            self.answered = true;
            self.keep_alive = false;
            if let Some(done) = self.done.take() {
                let _ = done.send(ConnAction::Close);
            }
            self.stream.take();
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidInput,
                "bad websocket version",
            ));
        }
        let accept = crate::ws::Ws::accept_key(&key);
        let resp = format!("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n");
        s.write_all(resp.as_bytes())?;
        s.flush()?;
        self.answered = true;
        self.streaming = false;
        self.keep_alive = false;
        let stream = self
            .stream
            .take()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotConnected, "no stream"))?;
        Ok(stream)
    }

    pub fn take_done_for_ws(&mut self) -> Option<mpsc::Sender<ConnAction>> {
        self.done.take()
    }

    pub fn begin_stream(
        &mut self,
        status: u16,
        headers: &[(String, String)],
    ) -> std::io::Result<()> {
        if self.answered {
            return Err(std::io::Error::new(
                std::io::ErrorKind::AlreadyExists,
                "answered",
            ));
        }
        let s = self
            .stream
            .as_mut()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotConnected, "no stream"))?;
        let reason = http::reason(status);
        let mut out = Vec::new();
        let _ = write!(out, "HTTP/1.1 {} {}\r\n", status, reason);
        let mut has_conn = false;
        for (k, v) in headers {
            if k.eq_ignore_ascii_case("connection") {
                has_conn = true;
            }
            let _ = write!(out, "{}: {}\r\n", k, v);
        }
        if self.http_minor == 1 {
            let _ = write!(out, "Transfer-Encoding: chunked\r\n");
        }
        if !has_conn {
            let _ = write!(out, "Connection: close\r\n");
        }
        let _ = write!(out, "\r\n");
        s.write_all(&out)?;
        s.flush()?;
        self.answered = true;
        self.streaming = true;
        self.keep_alive = false;
        Ok(())
    }

    pub fn stream_write(&mut self, data: &[u8]) -> std::io::Result<()> {
        if !self.streaming {
            return Err(std::io::Error::new(
                std::io::ErrorKind::NotConnected,
                "not streaming",
            ));
        }
        if data.is_empty() {
            // a zero-size chunk is the end marker of chunked encoding: never send it from a write
            return Ok(());
        }
        let s = self
            .stream
            .as_mut()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotConnected, "no stream"))?;
        if self.http_minor == 1 {
            let mut out = Vec::new();
            let _ = write!(out, "{:X}\r\n", data.len());
            out.extend_from_slice(data);
            out.extend_from_slice(b"\r\n");
            s.write_all(&out)?;
        } else {
            s.write_all(data)?;
        }
        s.flush()
    }

    pub fn stream_ping(&mut self) -> std::io::Result<()> {
        self.stream_write(b"event: ping\ndata: {\"type\":\"ping\"}\n\n")
    }

    pub fn stream_end(&mut self) -> std::io::Result<()> {
        if !self.streaming {
            return Err(std::io::Error::new(
                std::io::ErrorKind::NotConnected,
                "not streaming",
            ));
        }
        let s = self
            .stream
            .as_mut()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotConnected, "no stream"))?;
        if self.http_minor == 1 {
            s.write_all(b"0\r\n\r\n")?;
            s.flush()?;
        }
        self.streaming = false;
        if let Some(done) = self.done.take() {
            let _ = done.send(ConnAction::Close);
        }
        self.stream.take();
        Ok(())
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
        let cfg = conn::ConnCfg {
            max_header,
            max_body,
            max_conn,
            idle,
        };
        let ctx = conn::ConnCtx {
            queue: queue.clone(),
            stop: srv2.stop.clone(),
            stats: stats.clone(),
            cfg,
        };
        let handle = thread::Builder::new()
            .name("kk-accept".to_string())
            .spawn(move || conn::accept_loop(srv2, ctx))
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

    pub fn stop(&self, drain: Duration) -> bool {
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
        let deadline = std::time::Instant::now() + drain;
        loop {
            let active = self.stats.active_requests.load(Ordering::SeqCst);
            let conns = self.stats.active_connections.load(Ordering::SeqCst);
            if active == 0 && conns == 0 {
                return true;
            }
            if std::time::Instant::now() >= deadline {
                return false;
            }
            thread::sleep(Duration::from_millis(10));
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

pub(crate) fn header_eq(headers: &[(String, String)], name: &str, value: &str) -> bool {
    headers
        .iter()
        .any(|(k, v)| k.eq_ignore_ascii_case(name) && v.eq_ignore_ascii_case(value))
}
