// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Peter Kokosharov (see LICENSE)
// AI models: openai/gpt-5.4

//! Kernel event/log queue polled by Python.
//!
//! What and why: the Rust kernel cannot call into Python logging. Instead it pushes small log events
//! into a bounded in-memory queue. Python polls with `kk_events_next()` and forwards events to
//! Python's `logging` module. The queue drops the oldest event when full so logging never blocks
//! the hot path forever.

use std::collections::VecDeque;
use std::sync::{Condvar, Mutex, OnceLock};
use std::time::{SystemTime, UNIX_EPOCH};

pub const KK_LOG_ERROR: i32 = 1;
pub const KK_LOG_WARN: i32 = 2;
pub const KK_LOG_INFO: i32 = 3;
pub const KK_LOG_DEBUG: i32 = 4;

const QUEUE_CAP: usize = 1024;

#[derive(Clone, Debug)]
pub struct EventRecord {
    pub level: i32,
    pub ts_ms: u64,
    pub target: String,
    pub msg: String,
}

struct QueueState {
    deque: VecDeque<EventRecord>,
    dropped_total: u64,
    reported_dropped: u64,
    level: i32,
}

struct Queue {
    state: Mutex<QueueState>,
    // Condvar wakes a waiting poller when a new event is pushed.
    cv: Condvar,
}

fn global() -> &'static Queue {
    static Q: OnceLock<Queue> = OnceLock::new();
    Q.get_or_init(|| Queue {
        state: Mutex::new(QueueState {
            deque: VecDeque::new(),
            dropped_total: 0,
            reported_dropped: 0,
            level: KK_LOG_INFO,
        }),
        cv: Condvar::new(),
    })
}

fn now_ms() -> u64 {
    // SystemTime can be before UNIX_EPOCH on a broken clock; clamp to 0.
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

pub fn set_level(level: i32) -> Result<(), &'static str> {
    if !(KK_LOG_ERROR..=KK_LOG_DEBUG).contains(&level) {
        return Err("log level must be 1..4");
    }
    let q = global();
    let mut st = q.state.lock().unwrap_or_else(|e| e.into_inner());
    st.level = level;
    Ok(())
}

pub fn emit(level: i32, target: &str, msg: &str) {
    let q = global();
    let mut st = q.state.lock().unwrap_or_else(|e| e.into_inner());
    if level > st.level {
        return;
    }
    if st.deque.len() == QUEUE_CAP {
        // Drop oldest to keep the queue bounded.
        let _ = st.deque.pop_front();
        st.dropped_total += 1;
    }
    st.deque.push_back(EventRecord {
        level,
        ts_ms: now_ms(),
        target: target.to_string(),
        msg: msg.to_string(),
    });
    q.cv.notify_one();
}

#[derive(Debug)]
pub struct NextEvent {
    pub record: EventRecord,
    pub dropped: u64,
}

/// Wait for next event. Returns None on timeout.
pub fn next(timeout_ms: i32) -> Option<NextEvent> {
    let q = global();
    let mut st = q.state.lock().unwrap_or_else(|e| e.into_inner());
    let timeout = if timeout_ms < 0 { 0 } else { timeout_ms as u64 };
    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout);

    loop {
        if let Some(record) = st.deque.pop_front() {
            let dropped = st.dropped_total.saturating_sub(st.reported_dropped);
            st.reported_dropped = st.dropped_total;
            return Some(NextEvent { record, dropped });
        }
        let now = std::time::Instant::now();
        if now >= deadline {
            return None;
        }
        let remaining = deadline.saturating_duration_since(now);
        // wait_timeout releases the mutex while waiting and re-locks on wake/timeout.
        let (guard, _wait_result) =
            q.cv.wait_timeout(st, remaining)
                .unwrap_or_else(|e| e.into_inner());
        st = guard;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex as StdMutex;

    // Tests share the global queue, so serialize them.
    static TEST_LOCK: StdMutex<()> = StdMutex::new(());

    fn clear_queue() {
        let q = global();
        let mut st = q.state.lock().unwrap();
        st.deque.clear();
        st.dropped_total = 0;
        st.reported_dropped = 0;
        st.level = KK_LOG_INFO;
    }

    #[test]
    fn timeout_returns_none() {
        let _g = TEST_LOCK.lock().unwrap();
        clear_queue();
        let t0 = std::time::Instant::now();
        let got = next(30);
        assert!(got.is_none());
        assert!(t0.elapsed() >= std::time::Duration::from_millis(20));
    }

    #[test]
    fn level_filter_drops_debug_by_default() {
        let _g = TEST_LOCK.lock().unwrap();
        clear_queue();
        emit(KK_LOG_DEBUG, "test", "hidden");
        emit(KK_LOG_WARN, "test", "shown");
        let ev = next(100).expect("event");
        assert_eq!(ev.record.level, KK_LOG_WARN);
        assert_eq!(ev.record.msg, "shown");
        assert!(next(10).is_none());
    }

    #[test]
    fn overflow_drops_oldest_and_reports_dropped() {
        let _g = TEST_LOCK.lock().unwrap();
        clear_queue();
        set_level(KK_LOG_DEBUG).unwrap();
        for i in 0..(QUEUE_CAP + 5) {
            emit(KK_LOG_INFO, "test", &format!("m{i}"));
        }
        // First delivered should be m5 (0..4 dropped).
        let ev = next(100).expect("event");
        assert_eq!(ev.record.msg, "m5");
        assert_eq!(ev.dropped, 5);
        // Next should report 0 dropped since previous next().
        let ev2 = next(100).expect("event");
        assert_eq!(ev2.record.msg, "m6");
        assert_eq!(ev2.dropped, 0);
    }
}
