// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! Minimal HTTP/1.1 server for the kernel (S03).
//!
//! What and why: Python needs a small, fast HTTP server for the gateway. This module accepts TCP
//! connections, parses one HTTP request per connection (keep-alive comes in S04), and hands it to
//! Python through the C ABI. Python responds through the ABI; unanswered requests get a 500.

mod http;

use std::collections::VecDeque;
use std::io::Write;
use std::net::{TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::Duration;

pub struct Server {
    port: u16,
    stop: Arc<AtomicBool>,
    queue: Arc<Queue>,
    listener: Mutex<Option<TcpListener>>,
    accept_thread: Mutex<Option<thread::JoinHandle<()>>>,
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
}

impl Request {
    pub fn take_for_response(&mut self) -> Option<TcpStream> {
        if self.answered {
            return None;
        }
        self.answered = true;
        self.stream.take()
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
            "127.0.0.1"
        } else {
            &opts.host
        };
        let listener = TcpListener::bind((host, opts.port))?;
        let port = listener.local_addr()?.port();
        listener.set_nonblocking(true)?;
        let queue = Arc::new(Queue::new(opts.queue_len.max(1) as usize));
        let srv = Arc::new(Self {
            port,
            stop: Arc::new(AtomicBool::new(false)),
            queue: queue.clone(),
            listener: Mutex::new(Some(listener)),
            accept_thread: Mutex::new(None),
        });
        let srv2 = srv.clone();
        let max_header = opts.max_header_bytes.max(1) as usize;
        let max_body = opts.max_body as usize;
        let handle = thread::Builder::new()
            .name("kk-accept".to_string())
            .spawn(move || accept_loop(srv2, queue, max_header, max_body))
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
        // Drop listener to unblock accept loop.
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

fn accept_loop(srv: Arc<Server>, queue: Arc<Queue>, max_header: usize, max_body: usize) {
    loop {
        if srv.stop.load(Ordering::SeqCst) {
            break;
        }
        let listener = srv.listener.lock().unwrap_or_else(|e| e.into_inner());
        let Some(ls) = listener.as_ref() else { break };
        match ls.accept() {
            Ok((stream, addr)) => {
                drop(listener);
                let q = queue.clone();
                let stop = srv.stop.clone();
                // Small stack is enough for this simple parsing path.
                let _ = thread::Builder::new()
                    .name("kk-conn".to_string())
                    .stack_size(256 * 1024)
                    .spawn(move || handle_conn(stream, addr, q, stop, max_header, max_body));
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

fn handle_conn(
    mut stream: TcpStream,
    addr: std::net::SocketAddr,
    queue: Arc<Queue>,
    stop: Arc<AtomicBool>,
    max_header: usize,
    max_body: usize,
) {
    let _ = stream.set_nonblocking(false);
    let _ = stream.set_read_timeout(Some(Duration::from_secs(30)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(60)));
    if stop.load(Ordering::SeqCst) {
        return;
    }
    let parsed = match http::read_request(&mut stream, max_header, max_body) {
        Ok(r) => r,
        Err(resp) => {
            let _ = stream.write_all(resp.as_bytes());
            let _ = stream.flush();
            return;
        }
    };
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
    });
    if let Err(mut r) = queue.push(req) {
        if let Some(s) = r.take_for_response() {
            respond(s, 503, &[], b"{\"type\":\"error\",\"error\":{\"type\":\"api_error\",\"message\":\"server busy\"}}");
        }
    }
}

pub fn respond(mut stream: TcpStream, status: u16, headers: &[(String, String)], body: &[u8]) {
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
        let _ = write!(out, "Connection: close\r\n");
    }
    let _ = write!(out, "\r\n");
    out.extend_from_slice(body);
    let _ = stream.write_all(&out);
    let _ = stream.flush();
}

pub fn respond_500(stream: TcpStream) {
    let body = b"{\"type\":\"error\",\"error\":{\"type\":\"api_error\",\"message\":\"internal server error\"}}";
    respond(stream, 500, &[], body);
}
