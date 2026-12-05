// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

//! One curl transfer on its own thread: easy-handle setup, callbacks that feed the Response channel, error mapping.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::SyncSender;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::client::{Request, RespChunk};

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

/// Install the header, body and progress callbacks. Returns the flag the progress callback sets on idle timeout.
fn set_callbacks(
    easy: &mut curl::easy::Easy,
    tx: &SyncSender<RespChunk>,
    req: &Request,
    cancel: Arc<AtomicBool>,
) -> Arc<AtomicBool> {
    let txh = tx.clone();
    let _ = easy.header_function(move |data| {
        let Ok(line) = std::str::from_utf8(data) else {
            return true;
        };
        let line = line.trim_end_matches(['\r', '\n']);
        let chunk = if line.to_ascii_lowercase().starts_with("http/") {
            line.split_whitespace()
                .nth(1)
                .and_then(|s| s.parse::<u16>().ok())
                .map(RespChunk::Status)
        } else if line.is_empty() {
            Some(RespChunk::HeadEnd)
        } else {
            line.split_once(':')
                .map(|(k, v)| RespChunk::Header(k.trim().to_string(), v.trim_start().to_string()))
        };
        // false = receiver gone (Response dropped): abort the transfer
        chunk.is_none_or(|c| txh.send(c).is_ok())
    });
    let txb = tx.clone();
    let _ = easy.write_function(move |data| {
        // send blocks while the channel is full (backpressure); Err = Response dropped, abort
        match txb.send(RespChunk::Body(data.to_vec())) {
            Ok(()) => Ok(data.len()),
            Err(_) => Ok(0),
        }
    });
    // The progress callback runs about once a second even when no data moves. It implements the idle timeout
    // (no byte up or down for `idle`; not a total limit, a live stream may run for hours) and the cancel flag.
    let idle = Duration::from_millis(u64::from(if req.timeout_ms == 0 { 60000 } else { req.timeout_ms }));
    let timed_out = Arc::new(AtomicBool::new(false));
    let timed_out2 = timed_out.clone();
    let mut last = (0.0f64, Instant::now());
    let _ = easy.progress(true);
    let _ = easy.progress_function(move |_, dl, _, ul| {
        if cancel.load(Ordering::Relaxed) {
            return false;
        }
        if dl + ul != last.0 {
            last = (dl + ul, Instant::now());
        } else if last.1.elapsed() >= idle {
            timed_out2.store(true, Ordering::Relaxed);
            return false;
        }
        true
    });
    timed_out
}

pub(crate) fn run_transfer(
    easy: &mut curl::easy::Easy,
    req: &Request,
    tx: &SyncSender<RespChunk>,
    ua: &str,
    ca: &str,
    connect_timeout: u32,
    cancel: Arc<AtomicBool>,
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

    let timed_out = set_callbacks(easy, tx, req, cancel);

    match easy.perform() {
        Ok(()) => true,
        Err(e) => {
            let (msg, code) = if timed_out.load(Ordering::Relaxed) {
                (format!("timeout: {}", host_port(&req.url)), -5)
            } else {
                map_err(&e, &req.url)
            };
            let _ = tx.send(RespChunk::Err(msg, code));
            false
        }
    }
}
