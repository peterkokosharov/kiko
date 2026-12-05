// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

//! Upstream HTTP client using system libcurl (S07/S08).

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, SyncSender, TryRecvError};
use std::sync::{Arc, Mutex, Once};
use std::thread;
use std::time::{Duration, Instant};

use crate::transfer::run_transfer;

/// Chunks the transfer thread may have queued before curl is held back (backpressure).
const CHAN_CAP: usize = 8;
/// Unread body bytes a Response keeps before it stops taking more from the transfer thread.
const MAX_BUFFERED: usize = 256 * 1024;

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
    /// The blank line that ends one header block.
    HeadEnd,
    Body(Vec<u8>),
    Done,
    Err(String, i32),
}

pub struct Response {
    rx: Receiver<RespChunk>,
    /// Set when the Response is dropped: aborts the curl transfer (see the progress callback).
    cancel: Arc<AtomicBool>,
    status: u16,
    headers: Vec<(String, String)>,
    head_done: bool,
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

    /// A pooled idle connection for `key`, or None (the caller then opens a new one at once).
    fn take_easy(&self, key: &str) -> Option<curl::easy::Easy> {
        let mut p = self.pool.lock().unwrap_or_else(|e| e.into_inner());
        let now = Instant::now();
        let v = p.get_mut(key)?;
        while let Some((ts, easy)) = v.pop() {
            if now.duration_since(ts) <= self.idle_ttl {
                return Some(easy);
            }
        }
        None
    }

    fn spawn_transfer(
        &self,
        req: Request,
        tx: SyncSender<RespChunk>,
        cancel: Arc<AtomicBool>,
    ) -> Result<(), (String, i32)> {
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
                let ok = run_transfer(&mut easy, &req, &tx, &ua, &ca, connect_timeout, cancel);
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
        let (tx, rx) = std::sync::mpsc::sync_channel::<RespChunk>(CHAN_CAP);
        let cancel = Arc::new(AtomicBool::new(false));
        let mut resp = Response {
            rx,
            cancel: cancel.clone(),
            status: 0,
            headers: Vec::new(),
            head_done: false,
            body_buf: Vec::new(),
            body_pos: 0,
            done: false,
            err: None,
            line_buf: Vec::new(),
            sse: crate::sse::Parser::new(),
        };
        // On any error below `resp` is dropped, which cancels the transfer.
        self.spawn_transfer(req, tx, cancel)?;
        resp.wait_for_head()?;
        Ok(resp)
    }
}

impl Drop for Response {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}

impl Response {
    fn apply(&mut self, item: RespChunk) {
        match item {
            RespChunk::Status(s) => {
                // a new header block (1xx, then the final one): start over
                self.status = s;
                self.headers.clear();
            }
            RespChunk::Header(k, v) => self.headers.push((k, v)),
            RespChunk::HeadEnd => {
                if self.status >= 200 {
                    self.head_done = true;
                }
            }
            RespChunk::Body(b) => self.body_buf.extend_from_slice(&b),
            RespChunk::Done => self.done = true,
            RespChunk::Err(m, c) => {
                self.err = Some((m, c));
                self.done = true;
            }
        }
    }

    /// Wait until the whole head (status line and all headers) has arrived.
    fn wait_for_head(&mut self) -> Result<(), (String, i32)> {
        loop {
            self.pull();
            if let Some(e) = self.err.clone() {
                return Err(e);
            }
            if self.head_done || self.done {
                return Ok(());
            }
            self.wait_one();
        }
    }

    /// Take what is ready, but never buffer more than MAX_BUFFERED unread body bytes.
    fn pull(&mut self) {
        while self.body_buf.len() - self.body_pos < MAX_BUFFERED {
            match self.rx.try_recv() {
                Ok(item) => self.apply(item),
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => {
                    self.lost();
                    break;
                }
            }
        }
    }

    /// Block for the next item from the transfer thread.
    fn wait_one(&mut self) {
        match self.rx.recv() {
            Ok(item) => self.apply(item),
            Err(_) => self.lost(),
        }
    }

    /// The transfer thread ended without Done/Err (it panicked).
    fn lost(&mut self) {
        if !self.done {
            self.err = Some(("connection lost".to_string(), -6));
            self.done = true;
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
            self.wait_one();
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
            self.wait_one();
        }
    }
}
