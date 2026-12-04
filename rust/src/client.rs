// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! Upstream HTTP client using system libcurl (S07/S08).

use std::collections::{HashMap, VecDeque};
use std::sync::mpsc::SyncSender;
use std::sync::{Arc, Condvar, Mutex, Once};
use std::thread;
use std::time::{Duration, Instant};

type Pool = Arc<Mutex<HashMap<String, Vec<(Instant, curl::easy::Easy)>>>>;

pub struct Client {
    pub user_agent: String,
    pub ca_bundle: String,
    pub connect_timeout_ms: u32,
    pub max_idle: usize,
    pub idle_ttl: Duration,
    pool: Pool,
}

pub struct Request {
    pub method: String,
    pub url: String,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
    pub timeout_ms: u32,
}

#[derive(Debug)]
pub enum RespChunk {
    Status(u16),
    Header(String, String),
    Body(Vec<u8>),
    Done,
    Err(String, i32),
}

struct State {
    q: VecDeque<RespChunk>,
    closed: bool,
}

pub struct Response {
    state: Arc<(Mutex<State>, Condvar)>,
    status: u16,
    headers: Vec<(String, String)>,
    body_buf: Vec<u8>,
    body_pos: usize,
    done: bool,
    err: Option<(String, i32)>,
    line_buf: Vec<u8>,
    sse: crate::sse::Parser,
}

impl Client {
    pub fn new(
        user_agent: String,
        ca_bundle: String,
        connect_timeout_ms: u32,
        max_idle: u32,
        idle_ttl_ms: u32,
    ) -> Self {
        static INIT: Once = Once::new();
        INIT.call_once(|| {
            curl::init();
        });
        Self {
            user_agent,
            ca_bundle,
            connect_timeout_ms,
            max_idle: max_idle as usize,
            idle_ttl: Duration::from_millis(if idle_ttl_ms == 0 {
                30000
            } else {
                idle_ttl_ms as u64
            }),
            pool: Arc::new(Mutex::new(HashMap::new())),
        }
    }

    fn pool_key(url: &str) -> String {
        let scheme = url.split_once("://").map(|x| x.0).unwrap_or("http");
        let rest = url.split_once("://").map(|x| x.1).unwrap_or(url);
        let host = rest
            .split('/')
            .next()
            .unwrap_or(rest)
            .rsplit('@')
            .next()
            .unwrap_or(rest);
        format!("{}://{}", scheme, host.to_ascii_lowercase())
    }

    fn take_easy(&self, key: &str) -> Option<curl::easy::Easy> {
        // brief retry to absorb reclaim race after a finished request
        for _ in 0..20 {
            let mut p = self.pool.lock().unwrap_or_else(|e| e.into_inner());
            let now = Instant::now();
            if let Some(v) = p.get_mut(key) {
                while let Some((ts, easy)) = v.pop() {
                    if now.duration_since(ts) <= self.idle_ttl {
                        return Some(easy);
                    }
                }
            }
            drop(p);
            if self.max_idle == 0 {
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        None
    }

    fn spawn_transfer(&self, req: Request, tx: SyncSender<RespChunk>) -> Result<(), (String, i32)> {
        let ua = if self.user_agent.is_empty() {
            format!("kiko-kernel/{}", env!("CARGO_PKG_VERSION"))
        } else {
            self.user_agent.clone()
        };
        let ca = self.ca_bundle.clone();
        let connect_timeout = if self.connect_timeout_ms == 0 {
            10000
        } else {
            self.connect_timeout_ms
        };
        let key = Self::pool_key(&req.url);
        let mut easy = self.take_easy(&key).unwrap_or_else(curl::easy::Easy::new);
        easy.reset();
        let (pool, idle_ttl, max_idle, key2) =
            (self.pool.clone(), self.idle_ttl, self.max_idle, key);
        thread::Builder::new()
            .name("kk-http".to_string())
            .spawn(move || {
                let ok = run_transfer(&mut easy, &req, &tx, &ua, &ca, connect_timeout);
                if ok {
                    if max_idle > 0 {
                        let mut p = pool.lock().unwrap_or_else(|e| e.into_inner());
                        let v = p.entry(key2).or_default();
                        let now = Instant::now();
                        v.retain(|(ts, _)| now.duration_since(*ts) <= idle_ttl);
                        if v.len() < max_idle {
                            v.push((Instant::now(), easy));
                        }
                    }
                    let _ = tx.send(RespChunk::Done);
                }
            })
            .map_err(|e| (format!("http thread: {e}"), -2))?;
        Ok(())
    }

    pub fn send(&self, req: Request) -> Result<Response, (String, i32)> {
        let (tx, rx) = std::sync::mpsc::sync_channel::<RespChunk>(8);
        self.spawn_transfer(req, tx)?;
        let state = Arc::new((
            Mutex::new(State {
                q: VecDeque::new(),
                closed: false,
            }),
            Condvar::new(),
        ));
        let st2 = state.clone();
        thread::Builder::new()
            .name("kk-http-pump".to_string())
            .spawn(move || {
                while let Ok(item) = rx.recv() {
                    let mut g = st2.0.lock().unwrap_or_else(|e| e.into_inner());
                    g.q.push_back(item);
                    st2.1.notify_all();
                }
                let mut g = st2.0.lock().unwrap_or_else(|e| e.into_inner());
                g.closed = true;
                st2.1.notify_all();
            })
            .map_err(|e| (format!("http pump thread: {e}"), -2))?;
        let mut resp = Response {
            state,
            status: 0,
            headers: Vec::new(),
            body_buf: Vec::new(),
            body_pos: 0,
            done: false,
            err: None,
            line_buf: Vec::new(),
            sse: crate::sse::Parser::new(),
        };
        resp.wait_for_head()?;
        Ok(resp)
    }
}

fn host_port(url: &str) -> String {
    let no_scheme = url.split_once("://").map(|x| x.1).unwrap_or(url);
    let hostpart = no_scheme.split('/').next().unwrap_or(no_scheme);
    hostpart.rsplit('@').next().unwrap_or(hostpart).to_string()
}

fn map_err(e: &curl::Error, url: &str) -> (String, i32) {
    let host = host_port(url);
    let n = e.code();
    if matches!(n, 5..=7) {
        return (format!("connect failed: {host}"), -3);
    }
    if matches!(
        n,
        35 | 51 | 53 | 54 | 58..=60 | 64 | 66 | 77 | 80 | 82 | 83 | 90 | 91
    ) {
        return (format!("tls failed: {host}"), -4);
    }
    if n == 28 {
        return (format!("timeout: {host}"), -5);
    }
    if matches!(n, 18 | 52 | 55 | 56) {
        return (format!("connection lost: {host}"), -6);
    }
    (format!("http error: {host}"), -6)
}

fn setup_easy(
    easy: &mut curl::easy::Easy,
    req: &Request,
    ua: &str,
    ca: &str,
    connect_timeout: u32,
) {
    let _ = easy.url(&req.url);
    easy.signal(false).ok();
    let _ = easy.follow_location(false);
    let _ = easy.connect_timeout(Duration::from_millis(connect_timeout as u64));
    let timeout = if req.timeout_ms == 0 {
        60000
    } else {
        req.timeout_ms
    };
    let _ = easy.timeout(Duration::from_millis(timeout as u64));
    let _ = easy.useragent(ua);
    if !ca.is_empty() {
        let _ = easy.cainfo(ca);
    }
    match req.method.to_uppercase().as_str() {
        "GET" => {
            let _ = easy.get(true);
        }
        "POST" => {
            let _ = easy.post(true);
        }
        "PUT" => {
            let _ = easy.put(true);
        }
        "HEAD" => {
            let _ = easy.nobody(true);
        }
        m => {
            let _ = easy.custom_request(m);
        }
    }
}

fn set_body(easy: &mut curl::easy::Easy, req: &Request) {
    let body = req.body.clone();
    let body_pos = Arc::new(Mutex::new(0usize));
    let body_pos2 = body_pos.clone();
    if req.method.eq_ignore_ascii_case("post")
        || req.method.eq_ignore_ascii_case("put")
        || !req.body.is_empty()
    {
        let _ = easy.post_field_size(body.len() as u64);
        let body_data = body;
        let _ = easy.read_function(move |into| {
            let mut pos = body_pos2.lock().unwrap_or_else(|e| e.into_inner());
            if *pos >= body_data.len() {
                return Ok(0);
            }
            let n = std::cmp::min(into.len(), body_data.len() - *pos);
            into[..n].copy_from_slice(&body_data[*pos..*pos + n]);
            *pos += n;
            Ok(n)
        });
    }
}

fn run_transfer(
    easy: &mut curl::easy::Easy,
    req: &Request,
    tx: &SyncSender<RespChunk>,
    ua: &str,
    ca: &str,
    connect_timeout: u32,
) -> bool {
    setup_easy(easy, req, ua, ca, connect_timeout);
    let mut list = curl::easy::List::new();
    let mut has_expect = false;
    for (k, v) in &req.headers {
        if k.eq_ignore_ascii_case("expect") {
            has_expect = true;
        }
        let _ = list.append(&format!("{k}: {v}"));
    }
    if !has_expect {
        let _ = list.append("Expect:");
    }
    let _ = easy.http_headers(list);
    set_body(easy, req);

    let txh = tx.clone();
    let _ = easy.header_function(move |data| {
        if let Ok(line) = std::str::from_utf8(data) {
            let line = line.trim_end_matches(['\r', '\n']);
            if line.to_ascii_lowercase().starts_with("http/") {
                if let Some(code) = line
                    .split_whitespace()
                    .nth(1)
                    .and_then(|s| s.parse::<u16>().ok())
                {
                    let _ = txh.send(RespChunk::Status(code));
                }
            } else if let Some((k, v)) = line.split_once(':') {
                let _ = txh.send(RespChunk::Header(
                    k.trim().to_string(),
                    v.trim_start().to_string(),
                ));
            }
        }
        true
    });
    let txb = tx.clone();
    let _ = easy.write_function(move |data| {
        let _ = txb.send(RespChunk::Body(data.to_vec()));
        Ok(data.len())
    });

    match easy.perform() {
        Ok(()) => true,
        Err(e) => {
            let (msg, code) = map_err(&e, &req.url);
            let _ = tx.send(RespChunk::Err(msg, code));
            false
        }
    }
}

impl Response {
    fn wait_for_head(&mut self) -> Result<(), (String, i32)> {
        loop {
            self.pull();
            if let Some(e) = self.err.clone() {
                return Err(e);
            }
            if self.status != 0 || self.done {
                return Ok(());
            }
            let (lock, cv) = &*self.state;
            let g = lock.lock().unwrap_or_else(|e| e.into_inner());
            let _ = cv
                .wait_timeout(g, Duration::from_millis(100))
                .unwrap_or_else(|e| e.into_inner());
        }
    }

    fn pull(&mut self) {
        let (lock, _cv) = &*self.state;
        let mut g = lock.lock().unwrap_or_else(|e| e.into_inner());
        while let Some(item) = g.q.pop_front() {
            match item {
                RespChunk::Status(s) => self.status = s,
                RespChunk::Header(k, v) => self.headers.push((k, v)),
                RespChunk::Body(b) => self.body_buf.extend_from_slice(&b),
                RespChunk::Done => self.done = true,
                RespChunk::Err(m, c) => {
                    self.err = Some((m, c));
                    self.done = true;
                }
            }
        }
    }

    pub fn status(&self) -> u16 {
        self.status
    }
    pub fn header_count(&self) -> usize {
        self.headers.len()
    }
    pub fn header(&self, i: usize) -> Option<(&str, &str)> {
        self.headers.get(i).map(|(k, v)| (k.as_str(), v.as_str()))
    }

    fn read_byte_chunk(&mut self) -> Result<Option<Vec<u8>>, (String, i32)> {
        loop {
            self.pull();
            if self.body_pos < self.body_buf.len() {
                let n = std::cmp::min(self.body_buf.len() - self.body_pos, 65536);
                let b = self.body_buf[self.body_pos..self.body_pos + n].to_vec();
                self.body_pos += n;
                if self.body_pos > 65536 && self.body_pos > self.body_buf.len() / 2 {
                    self.body_buf.drain(..self.body_pos);
                    self.body_pos = 0;
                }
                return Ok(Some(b));
            }
            if let Some((m, c)) = self.err.clone() {
                return Err((m, c));
            }
            if self.done {
                return Ok(None);
            }
            let (lock, cv) = &*self.state;
            let g = lock.lock().unwrap_or_else(|e| e.into_inner());
            let _ = cv
                .wait_timeout(g, Duration::from_millis(100))
                .unwrap_or_else(|e| e.into_inner());
        }
    }

    pub fn next_line(&mut self) -> Result<Option<String>, (String, i32)> {
        const MAX: usize = 16 * 1024 * 1024;
        loop {
            if let Some(pos) = self.line_buf.iter().position(|&b| b == b'\n') {
                let mut line = self.line_buf.drain(..=pos).collect::<Vec<u8>>();
                if line.ends_with(b"\n") {
                    line.pop();
                }
                if line.ends_with(b"\r") {
                    line.pop();
                }
                return Ok(Some(String::from_utf8_lossy(&line).into_owned()));
            }
            match self.read_byte_chunk()? {
                Some(b) => {
                    if self.line_buf.len() + b.len() > MAX {
                        return Err(("sse line too large".to_string(), -7));
                    }
                    self.line_buf.extend_from_slice(&b);
                }
                None => {
                    if self.line_buf.is_empty() {
                        return Ok(None);
                    }
                    let line = std::mem::take(&mut self.line_buf);
                    let mut line = line;
                    if line.ends_with(b"\r") {
                        line.pop();
                    }
                    return Ok(Some(String::from_utf8_lossy(&line).into_owned()));
                }
            }
        }
    }

    pub fn next_event(&mut self) -> Result<Option<crate::sse::Event>, (String, i32)> {
        loop {
            let line = match self.next_line()? {
                Some(l) => l,
                None => {
                    return Ok(self.sse.finish());
                }
            };
            if let Some(ev) = self.sse.feed(&line) {
                return Ok(Some(ev));
            }
        }
    }

    pub fn read(&mut self, out: &mut [u8]) -> Result<usize, (String, i32, bool)> {
        loop {
            self.pull();
            if self.body_pos < self.body_buf.len() {
                let n = std::cmp::min(out.len(), self.body_buf.len() - self.body_pos);
                out[..n].copy_from_slice(&self.body_buf[self.body_pos..self.body_pos + n]);
                self.body_pos += n;
                if self.body_pos > 65536 && self.body_pos > self.body_buf.len() / 2 {
                    self.body_buf.drain(..self.body_pos);
                    self.body_pos = 0;
                }
                return Ok(n);
            }
            if let Some((m, c)) = self.err.clone() {
                return Err((m, c, false));
            }
            if self.done {
                return Ok(0);
            }
            let (lock, cv) = &*self.state;
            let g = lock.lock().unwrap_or_else(|e| e.into_inner());
            let _ = cv
                .wait_timeout(g, Duration::from_millis(100))
                .unwrap_or_else(|e| e.into_inner());
        }
    }
}
