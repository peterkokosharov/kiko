// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! Minimal RFC 6455 WebSocket (server side, S12).

use std::io::{Read, Write};
use std::net::TcpStream;

pub const WS_TEXT: i32 = 1;
pub const WS_BINARY: i32 = 2;

#[derive(Clone, Copy)]
pub struct WsOpts {
    pub max_frame: usize,
    pub max_message: usize,
}

impl Default for WsOpts {
    fn default() -> Self {
        Self {
            max_frame: 1024 * 1024,
            max_message: 1024 * 1024,
        }
    }
}

pub struct Ws {
    stream: TcpStream,
    opts: WsOpts,
    frag_kind: Option<i32>,
    frag_buf: Vec<u8>,
}

pub enum Recv {
    Msg { kind: i32, data: Vec<u8> },
    Closed,
    Timeout,
}

impl Ws {
    pub fn new(stream: TcpStream, opts: WsOpts) -> Self {
        Self {
            stream,
            opts,
            frag_kind: None,
            frag_buf: Vec::new(),
        }
    }

    pub fn accept_key(client_key: &str) -> String {
        let mut input = client_key.trim().as_bytes().to_vec();
        input.extend_from_slice(b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11");
        let digest = sha1(&input);
        base64_encode(&digest)
    }

    fn read_frame(&mut self) -> std::io::Result<Option<(bool, u8, Vec<u8>)>> {
        let mut h = [0u8; 2];
        match read_exact_or_timeout(&mut self.stream, &mut h) {
            Ok(true) => {}
            Ok(false) => return Ok(None),
            Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof => {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::UnexpectedEof,
                    "eof",
                ))
            }
            Err(e) => return Err(e),
        }
        let fin = (h[0] & 0x80) != 0;
        let opcode = h[0] & 0x0F;
        let masked = (h[1] & 0x80) != 0;
        let mut len = (h[1] & 0x7F) as u64;
        if len == 126 {
            let mut b = [0u8; 2];
            read_exact(&mut self.stream, &mut b)?;
            len = u16::from_be_bytes(b) as u64;
        } else if len == 127 {
            let mut b = [0u8; 8];
            read_exact(&mut self.stream, &mut b)?;
            len = u64::from_be_bytes(b);
        }
        if len > self.opts.max_frame as u64 {
            let _ = self.send_close(1009, "too big");
            return Err(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "too big",
            ));
        }
        let mut mask = [0u8; 4];
        if masked {
            read_exact(&mut self.stream, &mut mask)?;
        }
        let mut payload = vec![0u8; len as usize];
        if len > 0 {
            read_exact(&mut self.stream, &mut payload)?;
        }
        if masked {
            for (i, b) in payload.iter_mut().enumerate() {
                *b ^= mask[i % 4];
            }
        }
        Ok(Some((fin, opcode, payload)))
    }

    fn handle_data(
        &mut self,
        fin: bool,
        opcode: u8,
        payload: Vec<u8>,
    ) -> std::io::Result<Option<Recv>> {
        let kind = if opcode == 0x1 { WS_TEXT } else { WS_BINARY };
        if opcode == 0x1 || opcode == 0x2 {
            if fin {
                if kind == WS_TEXT && std::str::from_utf8(&payload).is_err() {
                    let _ = self.send_close(1007, "bad utf-8");
                    return Ok(Some(Recv::Closed));
                }
                return Ok(Some(Recv::Msg {
                    kind,
                    data: payload,
                }));
            }
            if payload.len() > self.opts.max_message {
                let _ = self.send_close(1009, "too big");
                return Ok(Some(Recv::Closed));
            }
            self.frag_kind = Some(kind);
            self.frag_buf = payload;
            return Ok(None);
        }
        // continuation
        let Some(kind) = self.frag_kind else {
            let _ = self.send_close(1002, "protocol error");
            return Ok(Some(Recv::Closed));
        };
        if self.frag_buf.len() + payload.len() > self.opts.max_message {
            let _ = self.send_close(1009, "too big");
            return Ok(Some(Recv::Closed));
        }
        self.frag_buf.extend_from_slice(&payload);
        if fin {
            let data = std::mem::take(&mut self.frag_buf);
            self.frag_kind = None;
            if kind == WS_TEXT && std::str::from_utf8(&data).is_err() {
                let _ = self.send_close(1007, "bad utf-8");
                return Ok(Some(Recv::Closed));
            }
            return Ok(Some(Recv::Msg { kind, data }));
        }
        Ok(None)
    }

    pub fn recv(&mut self, timeout_ms: i32) -> std::io::Result<Recv> {
        let dur = if timeout_ms < 0 {
            None
        } else {
            Some(std::time::Duration::from_millis(timeout_ms as u64))
        };
        self.stream.set_read_timeout(dur).ok();
        loop {
            let (fin, opcode, payload) = match self.read_frame() {
                Ok(Some(v)) => v,
                Ok(None) => return Ok(Recv::Timeout),
                Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof => return Ok(Recv::Closed),
                Err(e) => return Err(e),
            };
            match opcode {
                0x8 => {
                    let (code, reason) = parse_close(&payload);
                    let _ = self.send_close(code, &reason);
                    return Ok(Recv::Closed);
                }
                0x9 => {
                    self.send_frame(0xA, &payload)?;
                }
                0xA => {}
                0x0..=0x2 => {
                    if let Some(r) = self.handle_data(fin, opcode, payload)? {
                        return Ok(r);
                    }
                }
                _ => {
                    let _ = self.send_close(1002, "protocol error");
                    return Ok(Recv::Closed);
                }
            }
        }
    }

    pub fn send_msg(&mut self, kind: i32, data: &[u8]) -> std::io::Result<()> {
        let opcode = if kind == WS_TEXT { 0x1 } else { 0x2 };
        self.send_frame(opcode, data)
    }

    pub fn send_close(&mut self, code: u16, reason: &str) -> std::io::Result<()> {
        let mut payload = Vec::new();
        payload.extend_from_slice(&code.to_be_bytes());
        payload.extend_from_slice(reason.as_bytes());
        let _ = self.send_frame(0x8, &payload);
        Ok(())
    }

    fn send_frame(&mut self, opcode: u8, payload: &[u8]) -> std::io::Result<()> {
        let mut out = Vec::new();
        out.push(0x80 | (opcode & 0x0F));
        let len = payload.len();
        if len < 126 {
            out.push(len as u8);
        } else if len <= 65535 {
            out.push(126);
            out.extend_from_slice(&(len as u16).to_be_bytes());
        } else {
            out.push(127);
            out.extend_from_slice(&(len as u64).to_be_bytes());
        }
        out.extend_from_slice(payload);
        self.stream.write_all(&out)?;
        self.stream.flush()
    }
}

fn parse_close(payload: &[u8]) -> (u16, String) {
    if payload.len() >= 2 {
        let code = u16::from_be_bytes([payload[0], payload[1]]);
        let reason = String::from_utf8_lossy(&payload[2..]).to_string();
        (code, reason)
    } else {
        (1000, String::new())
    }
}

fn read_exact(r: &mut TcpStream, buf: &mut [u8]) -> std::io::Result<()> {
    let mut off = 0;
    while off < buf.len() {
        let n = r.read(&mut buf[off..])?;
        if n == 0 {
            return Err(std::io::Error::new(
                std::io::ErrorKind::UnexpectedEof,
                "eof",
            ));
        }
        off += n;
    }
    Ok(())
}

fn read_exact_or_timeout(r: &mut TcpStream, buf: &mut [u8]) -> std::io::Result<bool> {
    match r.read(&mut buf[0..1]) {
        Ok(0) => {
            return Err(std::io::Error::new(
                std::io::ErrorKind::UnexpectedEof,
                "eof",
            ))
        }
        Ok(_) => {}
        Err(e)
            if e.kind() == std::io::ErrorKind::WouldBlock
                || e.kind() == std::io::ErrorKind::TimedOut =>
        {
            return Ok(false)
        }
        Err(e) => return Err(e),
    }
    if buf.len() > 1 {
        read_exact(r, &mut buf[1..])?;
    }
    Ok(true)
}

fn base64_encode(data: &[u8]) -> String {
    const T: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    let mut i = 0;
    while i < data.len() {
        let b0 = data[i] as u32;
        let b1 = if i + 1 < data.len() {
            data[i + 1] as u32
        } else {
            0
        };
        let b2 = if i + 2 < data.len() {
            data[i + 2] as u32
        } else {
            0
        };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(T[((n >> 18) & 63) as usize] as char);
        out.push(T[((n >> 12) & 63) as usize] as char);
        out.push(if i + 1 < data.len() {
            T[((n >> 6) & 63) as usize] as char
        } else {
            '='
        });
        out.push(if i + 2 < data.len() {
            T[(n & 63) as usize] as char
        } else {
            '='
        });
        i += 3;
    }
    out
}

fn sha1(msg: &[u8]) -> [u8; 20] {
    let mut h = [
        0x67452301u32,
        0xEFCDAB89u32,
        0x98BADCFEu32,
        0x10325476u32,
        0xC3D2E1F0u32,
    ];
    let mut m = msg.to_vec();
    let bit_len = (m.len() as u64) * 8;
    m.push(0x80);
    while (m.len() % 64) != 56 {
        m.push(0);
    }
    m.extend_from_slice(&bit_len.to_be_bytes());
    for chunk in m.chunks(64) {
        let mut w = [0u32; 80];
        for (i, slot) in w.iter_mut().take(16).enumerate() {
            let j = i * 4;
            *slot = u32::from_be_bytes([chunk[j], chunk[j + 1], chunk[j + 2], chunk[j + 3]]);
        }
        for i in 16..80usize {
            let v = w.get(i - 3).copied().unwrap_or(0)
                ^ w.get(i - 8).copied().unwrap_or(0)
                ^ w.get(i - 14).copied().unwrap_or(0)
                ^ w.get(i - 16).copied().unwrap_or(0);
            if let Some(slot) = w.get_mut(i) {
                *slot = v.rotate_left(1);
            }
        }
        let (mut a, mut b, mut c, mut d, mut e) = (h[0], h[1], h[2], h[3], h[4]);
        for (idx, &wi) in w.iter().enumerate() {
            let (f, k) = match idx {
                0..=19 => ((b & c) | ((!b) & d), 0x5A827999u32),
                20..=39 => (b ^ c ^ d, 0x6ED9EBA1u32),
                40..=59 => ((b & c) | (b & d) | (c & d), 0x8F1BBCDCu32),
                _ => (b ^ c ^ d, 0xCA62C1D6u32),
            };
            let tmp = a
                .rotate_left(5)
                .wrapping_add(f)
                .wrapping_add(e)
                .wrapping_add(k)
                .wrapping_add(wi);
            e = d;
            d = c;
            c = b.rotate_left(30);
            b = a;
            a = tmp;
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
    }
    let mut out = [0u8; 20];
    for (i, v) in h.iter().enumerate() {
        out[i * 4..i * 4 + 4].copy_from_slice(&v.to_be_bytes());
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rfc6455_accept_key() {
        let got = Ws::accept_key("dGhlIHNhbXBsZSBub25jZQ==");
        assert_eq!(got, "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=");
    }
}
