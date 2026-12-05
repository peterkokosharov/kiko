// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

use std::io::Write;
use std::net::TcpStream;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::Duration;

use super::{header_eq, http, ConnAction, Queue, Request, Server, Stats};

#[derive(Clone, Copy)]
pub(crate) struct ConnCfg {
    pub(crate) max_header: usize,
    pub(crate) max_body: usize,
    pub(crate) max_conn: u32,
    pub(crate) idle: Duration,
}

pub(crate) struct ConnCtx {
    pub(crate) queue: Arc<Queue>,
    pub(crate) stop: Arc<AtomicBool>,
    pub(crate) stats: Arc<Stats>,
    pub(crate) cfg: ConnCfg,
}

pub(crate) fn accept_loop(srv: Arc<Server>, ctx: ConnCtx) {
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
                    http::respond_simple(stream, 503, "server busy", false);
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
        streaming: false,
    });
    ctx.stats.total_requests.fetch_add(1, Ordering::SeqCst);
    ctx.stats.active_requests.fetch_add(1, Ordering::SeqCst);
    if let Err(mut r) = ctx.queue.push(req) {
        ctx.stats.rejected.fetch_add(1, Ordering::SeqCst);
        if let Some((s, done, _k)) = r.take_for_response() {
            http::respond_with_action(s, 503, &[], b"{\"type\":\"error\",\"error\":{\"type\":\"api_error\",\"message\":\"server busy\"}}", false, done);
        }
        ctx.stats.active_requests.fetch_sub(1, Ordering::SeqCst);
        return None;
    }
    // No time limit: a long stream or WebSocket must stay counted in active_* until the handle is done.
    // If the handle is dropped without a reply the sender is gone and recv returns Err.
    match rx.recv() {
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
