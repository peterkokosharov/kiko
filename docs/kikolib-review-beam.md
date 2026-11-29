# kikolib Review — Native Wrapping Philosophy

Date: 2026-11-29  
Scope: `/home/peterk/kiko/gateway/kikolib/` (17 modules, ~4,630 LOC)  
Reviewer: beam-free

## 1. Summary

kikolib is a stdlib-only Python library for kiko-lite. Its core design principle is **native OS wrapping**: instead of abstracting away OS services behind a cross-platform layer, it calls the native service on each platform (macOS Keychain, Linux secret-tool/kwallet/dcop, Windows Credential Manager/WinHTTP, POSIX signals).

**Verdict: The native-wrapping philosophy is correct and well-executed. The library is solid. A few modules are over-scoped, but the core is excellent.**

## 2. The Native Wrapping Philosophy — Is It Right?

### Why native wrapping is correct

| Approach | Cross-platform abstraction | Native wrapping (kikolib) |
|---|---|---|
| **Secrets** | One generic "secret store" that may not use the OS keychain | Uses macOS Keychain, Linux secret-tool, Windows Credential Manager — the real OS stores |
| **HTTP** | One HTTP client for all platforms | Stdlib on Linux/macOS, WinHTTP on Windows (better proxy/PAC/SChannel support) |
| **Signals** | `signal.signal()` (limited) | POSIX `sigaction`, `sd_notify` for systemd, watchdog |
| **File permissions** | `os.chmod` (basic) | `chmod 0o600`, atomic write, fsync, `os.replace` |
| **CA trust store** | `certifi` bundle (stale, separate from OS) | OS trust store (macOS Keychain, Windows cert store, Linux CA bundle) |

**Why native wrapping wins:**

1. **Reliability** — OS-native services are maintained by the OS vendor. A cross-platform abstraction breaks when the OS changes.
2. **Security** — The OS keychain is the secure storage. A generic "secret store" file is a vulnerability.
3. **Integration** — Native services integrate with the OS (Touch ID on macOS, Windows Hello, systemd on Linux).
4. **No dependency drift** — A cross-platform abstraction depends on a third-party library that may lag behind OS updates.

**The user's instinct is correct: demoting native services to a generic abstraction breaks things. kikolib's native wrapping is the right approach.**

### Where native wrapping is overdone

| Module | Lines | Assessment |
|---|---:|---|
| `winhttp.py` | 536 | WinHTTP via ctypes is 536 lines of platform-specific code for an optimization. The stdlib backend works on Windows. This is the weakest part of the native-wrapping strategy — it's a lot of code for marginal benefit. |
| `keystore.py` (dcop backend) | ~50 | KDE 3's `dcop` is dead. This is not "native wrapping" — it's legacy support for an OS that hasn't existed for 15 years. |
| `posix.py` | 157 | Good native wrapping. Signals, RSS, sd_notify, watchdog — all real OS features. Right amount of code. |

## 3. Module-by-Module Assessment

### factory.py (129 lines) — ✅ Excellent
- Thread-safe plugin registry. Clean API.
- **No issues.** This is the right amount of complexity.

### http.py (496 lines) — ✅ Good (native wrapping justified)
- Stdlib HTTP client with keep-alive pool, proxy CONNECT, SSE streaming
- Uses OS trust store (not certifi). This is the right approach.
- `abort()` has platform-specific behavior (Linux wakes, Windows handle-close, TLS no-op). This is documented and acceptable.
- **Concern:** 496 lines is a lot, but HTTP clients are inherently complex. The security notes (secrets never in messages) are excellent.

### server.py (771 lines) — ⚠️ Large but justified
- Threaded HTTP server with router, signals, systemd, RSS limit, drain
- **Concern:** 771 lines is the largest module. But this is a real HTTP server with real production features (systemd watchdog, RSS limits, graceful drain). If kiko needs these, they're justified.
- **Question:** Does kiko-lite actually use systemd watchdog and RSS limits? If not, this is over-engineered.

### sse.py (98 lines) — ✅ Good
- SSE encode/ping/parser. Clean, focused.

### websocket.py (541 lines) — ⚠️ Questionable
- Full WebSocket client in stdlib
- **Concern:** Is WebSocket actually used by kiko-lite? If not, this is dead weight.
- **Question:** What LLM API uses WebSocket? Most use SSE. If unused, remove.

### winhttp.py (536 lines) — ⚠️ Weakest native wrapping
- WinHTTP via ctypes on Windows
- **Concern:** 536 lines of ctypes for an optimization. The stdlib backend works on Windows. This is the one place where native wrapping goes too far — the benefit (better proxy/PAC/SChannel) doesn't justify 536 lines of fragile ctypes code.
- **Recommendation:** Make it optional (env var `KIKO_HTTP_IMPL=winhttp`). Default to stdlib. Keep the code but don't require it.

### keystore.py (335 lines) — ✅ Good (native wrapping justified)
- Uses OS-native secret stores (Keychain, secret-tool, Credential Manager, kwallet, dcop)
- **Concern:** dcop (KDE 3) is dead. Remove it.
- **Verdict:** Good native wrapping. The OS keychain integration is the right approach.

### config.py (534 lines) — ⚠️ Large
- "One source of paths, ports, typed settings"
- **Concern:** 534 lines. The "read on demand, never at import" rule is good, but the implementation is heavy.
- **Question:** Is this complexity necessary for a local proxy?

### tomlwrite.py (238 lines) — ⚠️ Over-engineered
- TOML writer that preserves comments, atomic writes, refuses unsafe edits
- **Concern:** 238 lines for TOML writing. The refusal logic is extensive. A simpler writer would suffice.
- **Verdict:** Well-intentioned but over-engineered.

### yaml_lite.py (367 lines) — ⚠️ Over-engineered
- Read-only YAML subset parser
- **Concern:** "Used only to import an old kiko.yaml once." 367 lines for a one-time import tool.
- **Verdict:** Over-engineered. Should be removed after migration.

### dotenv.py (123 lines) — ✅ Good
- Right size, focused.

### retry.py (119 lines) — ✅ Good
- Right complexity for retry policy.

### tokens.py (65 lines) — ✅ Good
- Simple, focused.

### posix.py (157 lines) — ✅ Good
- Native POSIX wrapping. Right amount of code.

### sse.py (98 lines) — ✅ Good
- Clean, focused.

### __init__.py (32 lines) — ✅ Good
- Clean module list, version check.

## 3. What's Genuinely Excellent

1. **Native OS wrapping** — the core philosophy is correct. OS-native services are more reliable than cross-platform abstractions.
2. **Security awareness** — secrets never in messages, env scrubbing, atomic writes, fsync, os.replace.
3. **Factory pattern** — clean plugin registry. Well-designed.
4. **Platform coverage** — Linux, macOS, Windows. Good.
5. **Stdlib only** — no external dependencies. Real achievement.
6. **Documentation** — README is thorough, modules are well-documented.

## 4. What's Wrong or Unnecessary

### A. Over-engineering in specific modules
| Module | Lines | Issue |
|---|---:|---|
| `yaml_lite.py` | 367 | One-time import tool, 367 lines |
| `winhttp.py` | 536 | Windows optimization, 536 lines of ctypes |
| `websocket.py` | 541 | Unclear if used |
| `tomlwrite.py` | 238 | 238 lines for TOML writing |
| `http.py` | 496 | HTTP client with keep-alive, proxy CONNECT |
| `server.py` | 771 | systemd, RSS limits, drain |
| `config.py` | 534 | Config management |

### B. Dead code risk
- `yaml_lite.py` — "used only to import an old kiko.yaml once"
- `dcop` backend in keystore — KDE 3, dead
- `winhttp.py` — only used if KIKO_CA_BUNDLE is not set and on Windows
- `websocket.py` — unclear if used

### C. Scope
kikolib started as "small stdlib-only library" but grew into a full application framework. 4,630 lines is not "small."

### D. Vendored copy in rex
rex vendors kikolib (pinned, SHA256SUMS-checked). Double maintenance.

## 5. What Could Be Removed

| Module | Lines | Recommendation |
|---|---:|---|
| `yaml_lite.py` | 367 | Remove after migration |
| `winhttp.py` | 536 | Make optional or remove |
| `websocket.py` | 541 | Remove if unused |
| `tomlwrite.py` | 238 | Simplify |
| `dcop` backend | ~50 | Remove (KDE 3 is dead) |

**Potential savings: ~1,700 lines (37% reduction)**

## 6. What's Genuinely Excellent

1. **Native OS wrapping** — the core philosophy is correct. OS-native services are more reliable than cross-platform abstractions.
2. **factory.py** — clean, thread-safe, well-designed. 129 lines of perfection.
3. **retry.py** — right complexity. 119 lines.
4. **tokens.py** — simple, focused. 65 lines.
5. **posix.py** — native POSIX wrapping. Right amount.
6. **sse.py** — clean, focused. 98 lines.
7. **Security awareness** — secrets never in messages, env scrubbing, atomic writes.
8. **Platform coverage** — Linux, macOS, Windows.

## 7. Bottom Line

kikolib's **native wrapping philosophy is correct**. The user's instinct — "if you demote native services to a generic abstraction, things break" — is right. OS-native services are more reliable, more secure, and better integrated than cross-platform abstractions.

The core (factory, http, server, config, keystore, sse, retry, posix, tokens, dotenv, logs) is solid. The periphery (yaml_lite, winhttp, websocket, tomlwrite) is over-engineered.

**Recommendation:** 
1. Remove `yaml_lite.py` after migration
2. Make `winhttp.py` optional or remove it
3. Verify `websocket.py` usage; remove if unused
4. Simplify `tomlwrite.py`
5. Remove `dcop` backend
6. Consider publishing kikolib as a pip package instead of vendoring

**The native wrapping is the right approach. The over-engineering is in the periphery, not the core.**