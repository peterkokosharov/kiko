// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4, claude-sonnet-5-5

//! Fallback token estimate (S11).

use serde_json::Value;

const PER_MESSAGE: u64 = 4;
const PER_TOOL: u64 = 8;

/// Estimate from raw bytes (about 4 bytes per token); the bytes need not be valid UTF-8.
pub fn estimate_bytes(bytes: &[u8]) -> u64 {
    (bytes.len() as u64).div_ceil(4)
}

pub fn estimate_text(text: &str) -> u64 {
    estimate_bytes(text.as_bytes())
}

fn json_compact(v: &Value) -> String {
    serde_json::to_string(v).unwrap_or_else(|_| v.to_string())
}

fn blocks(content: &Value) -> u64 {
    match content {
        Value::String(s) => estimate_text(s),
        Value::Array(arr) => {
            let mut total = 0u64;
            for b in arr {
                match b {
                    Value::String(s) => total += estimate_text(s),
                    Value::Object(map) => {
                        let t = map.get("type").and_then(|v| v.as_str()).unwrap_or("");
                        match t {
                            "text" => {
                                total += estimate_text(
                                    map.get("text").and_then(|v| v.as_str()).unwrap_or(""),
                                )
                            }
                            "thinking" => {
                                total += estimate_text(
                                    map.get("thinking").and_then(|v| v.as_str()).unwrap_or(""),
                                )
                            }
                            "tool_use" => {
                                total += estimate_text(
                                    map.get("name").and_then(|v| v.as_str()).unwrap_or(""),
                                );
                                let input = map
                                    .get("input")
                                    .cloned()
                                    .unwrap_or(Value::Object(Default::default()));
                                total += estimate_text(&json_compact(&input));
                            }
                            "tool_result" => {
                                let c = map
                                    .get("content")
                                    .cloned()
                                    .unwrap_or(Value::String(String::new()));
                                total += blocks(&c);
                            }
                            _ => {}
                        }
                    }
                    _ => {}
                }
            }
            total
        }
        _ => 0,
    }
}

pub fn estimate_messages(body: &Value) -> Result<u64, &'static str> {
    let obj = body.as_object().ok_or("body must be a JSON object")?;
    let mut total = 0u64;
    if let Some(system) = obj.get("system") {
        total += blocks(system);
    }
    if let Some(messages) = obj.get("messages").and_then(|v| v.as_array()) {
        for m in messages {
            if let Some(mobj) = m.as_object() {
                total += PER_MESSAGE;
                let content = mobj
                    .get("content")
                    .cloned()
                    .unwrap_or(Value::String(String::new()));
                total += blocks(&content);
            }
        }
    }
    if let Some(tools) = obj.get("tools").and_then(|v| v.as_array()) {
        for t in tools {
            if let Some(tobj) = t.as_object() {
                total += PER_TOOL;
                total += estimate_text(tobj.get("name").and_then(|v| v.as_str()).unwrap_or(""));
                total += estimate_text(
                    tobj.get("description")
                        .and_then(|v| v.as_str())
                        .unwrap_or(""),
                );
                let schema = tobj
                    .get("input_schema")
                    .cloned()
                    .unwrap_or(Value::Object(Default::default()));
                total += estimate_text(&json_compact(&schema));
            }
        }
    }
    Ok(total)
}
