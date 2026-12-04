// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! SSE encode/parser (S06).
//!
//! What and why: the gateway speaks Server-Sent Events. We encode outgoing frames and parse
//! upstream SSE streams with the same rules as kikolib.sse, but in Rust.

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Event {
    pub event: Option<String>,
    pub data: String,
    pub id: Option<String>,
}

pub fn encode(event: &str, data: &str) -> Vec<u8> {
    let mut out = String::new();
    if !event.is_empty() {
        let ev = event.replace(['\n', '\r'], " ");
        out.push_str("event: ");
        out.push_str(&ev);
        out.push('\n');
    }
    let normalized = data.replace("\r\n", "\n").replace('\r', "\n");
    for line in normalized.split('\n') {
        out.push_str("data: ");
        out.push_str(line);
        out.push('\n');
    }
    out.push('\n');
    out.into_bytes()
}

#[derive(Default)]
pub struct Parser {
    event: Option<String>,
    data: Vec<String>,
    id: Option<String>,
}

impl Parser {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn feed(&mut self, line: &str) -> Option<Event> {
        let line = line.trim_end_matches(['\r', '\n']);
        if line.is_empty() {
            return self.dispatch();
        }
        if line.starts_with(':') {
            return None;
        }
        let (name, value) = match line.find(':') {
            Some(i) => {
                let name = &line[..i];
                let mut value = &line[i + 1..];
                if let Some(v) = value.strip_prefix(' ') {
                    value = v;
                }
                (name, value)
            }
            None => (line, ""),
        };
        match name {
            "event" => self.event = Some(value.to_string()),
            "data" => self.data.push(value.to_string()),
            "id" => {
                if !value.contains('\0') {
                    self.id = Some(value.to_string());
                }
            }
            _ => {}
        }
        None
    }

    pub fn finish(&mut self) -> Option<Event> {
        self.dispatch()
    }

    fn dispatch(&mut self) -> Option<Event> {
        if self.data.is_empty() {
            self.event = None;
            return None;
        }
        let ev = Event {
            event: self.event.take().filter(|s| !s.is_empty()),
            data: self.data.join("\n"),
            id: self.id.clone(),
        };
        self.data.clear();
        Some(ev)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn encode_basic() {
        let b = encode("ping", "{\"type\":\"ping\"}");
        assert_eq!(b, b"event: ping\ndata: {\"type\":\"ping\"}\n\n");
    }

    #[test]
    fn parser_done() {
        let mut p = Parser::new();
        assert_eq!(p.feed("data: [DONE]"), None);
        let ev = p.feed("").unwrap();
        assert_eq!(ev.data, "[DONE]");
        assert_eq!(ev.event, None);
    }
}
