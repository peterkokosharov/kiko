// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! Retry policy and Retry-After parsing (S10).

#[derive(Clone, Debug)]
pub struct Policy {
    pub attempts: u32,
    pub backoff_base_ms: u32,
    pub backoff_cap_ms: u32,
    pub budget_ms: u32,
    pub jitter: bool,
    pub retry_on: Vec<u16>,
    pub ping_interval_ms: u32,
}

impl Default for Policy {
    fn default() -> Self {
        Self {
            attempts: 1,
            backoff_base_ms: 250,
            backoff_cap_ms: 8000,
            budget_ms: 30000,
            jitter: true,
            retry_on: vec![408, 429, 500, 502, 503, 504],
            ping_interval_ms: 5000,
        }
    }
}

pub fn parse_retry_after(value: &str, now_epoch_secs: f64) -> Option<f64> {
    let v = value.trim();
    if v.is_empty() {
        return None;
    }
    // numeric seconds
    if let Ok(n) = v.parse::<f64>() {
        if n.is_finite() {
            return Some(n);
        }
        return None;
    }
    // HTTP-date (IMF-fixdate)
    // Example: Fri, 15 Jan 2027 08:00:30 GMT
    parse_http_date(v).map(|t| t - now_epoch_secs)
}

fn parse_http_date(s: &str) -> Option<f64> {
    // Minimal IMF-fixdate parser: "Wed, 21 Oct 2015 07:28:00 GMT"
    let parts: Vec<&str> = s.split_whitespace().collect();
    if parts.len() != 6 {
        return None;
    }
    let day: u32 = parts[1].parse().ok()?;
    let month = match parts[2] {
        "Jan" => 1,
        "Feb" => 2,
        "Mar" => 3,
        "Apr" => 4,
        "May" => 5,
        "Jun" => 6,
        "Jul" => 7,
        "Aug" => 8,
        "Sep" => 9,
        "Oct" => 10,
        "Nov" => 11,
        "Dec" => 12,
        _ => return None,
    };
    let year: i64 = parts[3].parse().ok()?;
    let tm: Vec<&str> = parts[4].split(':').collect();
    if tm.len() != 3 {
        return None;
    }
    let hour: u32 = tm[0].parse().ok()?;
    let min: u32 = tm[1].parse().ok()?;
    let sec: u32 = tm[2].parse().ok()?;
    if parts[5] != "GMT" {
        return None;
    }
    Some(epoch_from_utc(year, month, day, hour, min, sec) as f64)
}

fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = y - if m <= 2 { 1 } else { 0 };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = m as i64 + if m > 2 { -3 } else { 9 };
    let doy = (153 * mp + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

fn epoch_from_utc(y: i64, m: u32, d: u32, hh: u32, mm: u32, ss: u32) -> i64 {
    days_from_civil(y, m, d) * 86400 + (hh as i64) * 3600 + (mm as i64) * 60 + ss as i64
}

pub fn backoff_delay_ms(policy: &Policy, attempt_index: u32) -> u64 {
    // attempt_index 0-based for the wait after first failure => base
    let mut delay = policy.backoff_base_ms as u64;
    for _ in 0..attempt_index {
        delay = delay.saturating_mul(2);
        if delay >= policy.backoff_cap_ms as u64 {
            delay = policy.backoff_cap_ms as u64;
            break;
        }
    }
    if delay > policy.backoff_cap_ms as u64 {
        delay = policy.backoff_cap_ms as u64;
    }
    if policy.jitter {
        // full jitter: random in [0, delay]
        // deterministic-ish fallback without rand dep: use time nanos
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .subsec_nanos() as u64;
        if delay == 0 {
            0
        } else {
            nanos % (delay + 1)
        }
    } else {
        delay
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn golden_retry_after() {
        let data: serde_json::Value =
            serde_json::from_str(include_str!("../tests/golden/retry_after.json")).unwrap();
        let now = data["now"].as_f64().unwrap();
        for c in data["cases"].as_array().unwrap() {
            let v = c["value"].as_str().unwrap();
            let got = parse_retry_after(v, now);
            let want = c["seconds"].as_f64();
            match (got, want) {
                (None, None) => {}
                (Some(g), Some(w)) => {
                    assert!((g - w).abs() < 0.001, "value={} got={} want={}", v, g, w)
                }
                _ => panic!("mismatch for {}: got={:?} want={:?}", v, got, want),
            }
        }
    }

    #[test]
    fn backoff_no_jitter_sequence() {
        let p = Policy {
            attempts: 5,
            backoff_base_ms: 1000,
            backoff_cap_ms: 8000,
            budget_ms: 90000,
            jitter: false,
            retry_on: vec![],
            ping_interval_ms: 1000,
        };
        assert_eq!(backoff_delay_ms(&p, 0), 1000);
        assert_eq!(backoff_delay_ms(&p, 1), 2000);
        assert_eq!(backoff_delay_ms(&p, 2), 4000);
        assert_eq!(backoff_delay_ms(&p, 3), 8000);
        assert_eq!(backoff_delay_ms(&p, 4), 8000);
    }
}
