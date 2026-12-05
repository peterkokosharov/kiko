// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

//! Tiny HTTP/1.1 request parsing helpers for S03.

use std::io::{Read, Write};
use std::net::TcpStream;
use std::sync::mpsc;

use super::ConnAction;

#[derive(Debug)]
pub struct Parsed {
    pub method: String,
    pub path: String,
    pub query: String,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
    pub http_minor: u8,
}

pub fn reason(status: u16) -> &'static str {
    match status {
        200 => "OK",
        201 => "Created",
        202 => "Accepted",
        204 => "No Content",
        301 => "Moved Permanently",
        302 => "Found",
        304 => "Not Modified",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        408 => "Request Timeout",
        409 => "Conflict",
        411 => "Length Required",
        413 => "Payload Too Large",
        426 => "Upgrade Required",
        431 => "Request Header Fields Too Large",
        415 => "Unsupported Media Type",
        422 => "Unprocessable Content",
        429 => "Too Many Requests",
        500 => "Internal Server Error",
        501 => "Not Implemented",
        502 => "Bad Gateway",
        503 => "Service Unavailable",
        504 => "Gateway Timeout",
        // unknown code: a generic phrase for its class, never "OK"
        _ => match status / 100 {
            1 => "Informational",
            2 => "Success",
            3 => "Redirection",
            4 => "Client Error",
            5 => "Server Error",
            _ => "Unknown",
        }
    }
}

fn error_response(status: u16, msg: &str) -> String {
    let body = format!(
        "{{\"type\":\"error\",\"error\":{{\"type\":\"api_error\",\"message\":\"{}\"}}}}",
        msg
    );
    format!(
        "HTTP/1.1 {} {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
        status,
        reason(status),
        body.len(),
        body
    )
}

fn read_headers(stream: &mut TcpStream, max_header: usize) -> Result<(Vec<u8>, usize), String> {
    let mut buf = Vec::with_capacity(8192);
    let mut tmp = [0u8; 8192];
    loop {
        let n = stream
            .read(&mut tmp)
            .map_err(|_| error_response(400, "bad request"))?;
        if n == 0 {
            return Err(error_response(400, "bad request"));
        }
        buf.extend_from_slice(&tmp[..n]);
        if buf.len() > max_header {
            return Err(error_response(431, "request headers too large"));
        }
        if let Some(pos) = find_header_end(&buf) {
            if pos > max_header {
                return Err(error_response(431, "request headers too large"));
            }
            return Ok((buf, pos));
        }
    }
}

fn read_body(
    stream: &mut TcpStream,
    buf: &[u8],
    hend: usize,
    content_length: usize,
) -> Result<Vec<u8>, String> {
    let mut body = Vec::with_capacity(content_length);
    let already = &buf[hend..];
    let take = std::cmp::min(already.len(), content_length);
    body.extend_from_slice(&already[..take]);
    while body.len() < content_length {
        let mut chunk = [0u8; 8192];
        let want = std::cmp::min(chunk.len(), content_length - body.len());
        let n = stream
            .read(&mut chunk[..want])
            .map_err(|_| error_response(400, "bad request"))?;
        if n == 0 {
            return Err(error_response(400, "bad request"));
        }
        body.extend_from_slice(&chunk[..n]);
    }
    Ok(body)
}

pub fn read_request(
    stream: &mut TcpStream,
    max_header: usize,
    max_body: usize,
) -> Result<Parsed, String> {
    let (buf, hend) = read_headers(stream, max_header)?;
    let mut headers = [httparse::EMPTY_HEADER; 64];
    let mut req = httparse::Request::new(&mut headers);
    let status = req
        .parse(&buf[..hend])
        .map_err(|_| error_response(400, "bad request"))?;
    if !status.is_complete() {
        return Err(error_response(400, "bad request"));
    }
    let method = req.method.unwrap_or("").to_string();
    let (path, query) = split_path_query(req.path.unwrap_or("/"));
    let http_minor = req.version.unwrap_or(1);
    let mut out_headers = Vec::new();
    let mut content_length: Option<usize> = None;
    let mut chunked = false;
    for h in req.headers.iter() {
        let name = h.name.to_string();
        let value = String::from_utf8_lossy(h.value).to_string();
        if name.eq_ignore_ascii_case("content-length") {
            // digits only; a repeated header must repeat the same number (request smuggling guard)
            let n = parse_content_length(&value)
                .ok_or_else(|| error_response(400, "bad content-length"))?;
            if content_length.is_some_and(|prev| prev != n) {
                return Err(error_response(400, "conflicting content-length"));
            }
            content_length = Some(n);
        }
        if name.eq_ignore_ascii_case("transfer-encoding")
            && value.to_ascii_lowercase().contains("chunked")
        {
            chunked = true;
        }
        out_headers.push((name, value));
    }
    if chunked {
        return Err(error_response(
            411,
            "chunked transfer encoding not supported",
        ));
    }
    let content_length = content_length.unwrap_or(0);
    if content_length > max_body {
        return Err(error_response(413, "request body too large"));
    }
    let body = read_body(stream, &buf, hend, content_length)?;
    Ok(Parsed {
        method,
        path,
        query,
        headers: out_headers,
        body,
        http_minor,
    })
}

fn parse_content_length(value: &str) -> Option<usize> {
    let v = value.trim();
    if v.is_empty() || !v.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    v.parse::<usize>().ok()
}

fn find_header_end(buf: &[u8]) -> Option<usize> {
    buf.windows(4).position(|w| w == b"\r\n\r\n").map(|p| p + 4)
}

fn split_path_query(raw: &str) -> (String, String) {
    if let Some(i) = raw.find('?') {
        (raw[..i].to_string(), raw[i + 1..].to_string())
    } else {
        (raw.to_string(), String::new())
    }
}

pub fn respond_with_action(
    mut stream: TcpStream,
    status: u16,
    headers: &[(String, String)],
    body: &[u8],
    keep_alive: bool,
    done: mpsc::Sender<ConnAction>,
) {
    let reason = reason(status);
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

pub fn respond_on_raw(
    mut stream: TcpStream,
    status: u16,
    headers: &[(String, String)],
    body: &[u8],
    keep_alive: bool,
) {
    let reason = reason(status);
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

pub fn respond_simple(stream: TcpStream, status: u16, msg: &str, keep_alive: bool) {
    let body = format!(
        "{{\"type\":\"error\",\"error\":{{\"type\":\"api_error\",\"message\":\"{}\"}}}}",
        msg
    );
    respond_on_raw(stream, status, &[], body.as_bytes(), keep_alive);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::net::{TcpListener, TcpStream};
    use std::thread;

    fn pair() -> (TcpStream, TcpStream) {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap();
        let t = thread::spawn(move || l.accept().unwrap().0);
        let c = TcpStream::connect(addr).unwrap();
        let s = t.join().unwrap();
        (c, s)
    }

    #[test]
    fn parse_good_get() {
        let (mut c, mut s) = pair();
        c.write_all(b"GET /hello?x=1 HTTP/1.1\r\nHost: a\r\n\r\n")
            .unwrap();
        let p = read_request(&mut s, 64 * 1024, 1024).unwrap();
        assert_eq!(p.method, "GET");
        assert_eq!(p.path, "/hello");
        assert_eq!(p.query, "x=1");
        assert_eq!(p.http_minor, 1);
    }

    #[test]
    fn bad_request_line() {
        let (mut c, mut s) = pair();
        c.write_all(b"NOTHTTP\r\n\r\n").unwrap();
        let err = read_request(&mut s, 64 * 1024, 1024).unwrap_err();
        assert!(err.contains("400"));
    }

    #[test]
    fn header_limit_431() {
        let (mut c, mut s) = pair();
        let big = "GET / HTTP/1.1\r\nX: ".to_string() + &"a".repeat(200) + "\r\n\r\n";
        c.write_all(big.as_bytes()).unwrap();
        let err = read_request(&mut s, 64, 1024).unwrap_err();
        assert!(err.contains("431"));
    }

    #[test]
    fn body_read_exact() {
        let (mut c, mut s) = pair();
        let body = b"0123456789";
        let req = format!(
            "POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: {}\r\n\r\n",
            body.len()
        );
        c.write_all(req.as_bytes()).unwrap();
        c.write_all(body).unwrap();
        let p = read_request(&mut s, 64 * 1024, 1024).unwrap();
        assert_eq!(p.method, "POST");
        assert_eq!(p.body, body);
    }
}
