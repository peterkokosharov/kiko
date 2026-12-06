<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-opus-5-5 -->

# kiko session auth: subscription logins next to API keys - design

Status: design only, 2026-11-28. No code changed. Input: owner's request (tray "Add model" should offer, next to
"API key", a "session auth" like Claude Code with a subscription plan: log in once, then it works without a key).

Rules that do not change: production code is Python stdlib only; kiko never returns, logs, exports or stores a
secret value in the DB (docs/design/2026-11-28-kiko-models-keys-ping-exchange.md); upstream format is OpenAI
chat completions only (docs/design/2026-11-28-openai-only-upstream.md).

Provider facts come from the pages in the Sources footer, fetched 2026-11-28 through a summarising fetch tool, so
exact wording may differ. **[unverified]** = not confirmed on an official page.

## 1. Verdict in short

* kiko must **never** do the subscription login itself, never hold, copy or refresh a subscription token, and never
  read the vendor CLI's credential file. For Anthropic and Google this is written in their terms; for the others it
  is the only path that stays inside documented behaviour.
* The compliant way to get "log in once" is the pattern kiko already runs for Claude (cgw): kiko starts the
  **vendor's own, unmodified CLI** in non-interactive mode; the CLI holds the session. Generalise that as
  `auth_type = cli_session`.
* A second compliant pattern, for API-billed cloud accounts: `token_cmd` - kiko asks the vendor CLI for a
  short-lived bearer token (`gcloud auth print-access-token`, `az account get-access-token`) and uses it as an
  API key. This is ordinary API billing with a login instead of a static key.
* Native OAuth inside kiko (`auth_type = oauth`) only for a provider that documents third-party OAuth clients for
  its API (for example Microsoft Entra ID device code for Azure OpenAI). Never for a consumer chat subscription.

## 2. Providers: mechanism and terms

| Provider / plan | Official mechanism | Session storage, refresh | Status / logout | Terms verdict for kiko |
|---|---|---|---|---|
| **Anthropic** Claude Pro/Max/Ultra (Consumer Terms), Team/Enterprise (Commercial Terms) | `claude auth login` (browser OAuth, code paste fallback); `claude -p` non-interactive; `claude setup-token` = 1-year token for `CLAUDE_CODE_OAUTH_TOKEN` | Windows: `%USERPROFILE%\.claude\.credentials.json` (plain file, profile ACL); macOS Keychain; Linux `~/.claude/.credentials.json` 0600; per account via `CLAUDE_CONFIG_DIR`. Login is refreshed by the CLI; it still ends on a date ("Using Claude Code doesn't extend the login") | `claude auth status --text` -> `Sign-in ends: between A and B`; `claude -p` warns on stderr under 10 days; `claude auth logout` | **Forbidden:** kiko offering Claude.ai login, storing or intermediating session tokens, routing other users' requests through a plan. **Allowed:** the user signing in to the unmodified `claude` binary with their own plan (explicit carve-out). **Grey:** kiko exposing that CLI as a general model endpoint to the owner's other tools (rex, aider, Codex): the ban names "third-party developers ... on behalf of their users", which a single-user local setup is not, but plan limits "assume ordinary, individual usage of Claude Code and the Agent SDK" and Consumer Terms 3.7 bans automated access "except ... where we otherwise explicitly permit it". |
| **OpenAI** ChatGPT plan via Codex CLI | `codex login` (browser), `codex login --device-auth` (beta, must be enabled in ChatGPT security settings); `codex exec` non-interactive, JSON Lines output | `~/.codex/auth.json` or OS keyring (`cli_auth_credentials_store = keyring/file/auto/ephemeral`), under `CODEX_HOME`; tokens refreshed during use | `codex login status`; `codex logout` | **Allowed:** `codex exec` with the ChatGPT sign-in (documented auth + documented non-interactive mode; OpenAI still calls API keys "the recommended default for automation"). **Grey:** reading `auth.json` and calling OpenAI with those tokens from kiko (community plugins do it; only an OpenAI employee's public endorsement, no clause in the terms). |
| **Google** Gemini CLI with personal Google login (Code Assist for individuals, AI Pro/Ultra) | browser OAuth inside the `gemini` CLI; `gemini -p --output-format json` headless | `~/.gemini/oauth_creds.json` [unverified]; refresh behaviour [unverified] | no documented status command [unverified] | **Forbidden:** "Directly accessing the services powering Gemini CLI ... using third-party software" (page updated 2026-04-10), named grounds for suspension; forum reports of 403 bans after OpenClaw/OpenCode use. **Grey-high:** wrapping the unmodified CLI (not named, same backend, automated enforcement). Recommendation: keep Gemini on an API key (kiko already does). |
| **Google** Vertex AI (Cloud billing) [from memory, not fetched] | `gcloud` login; short-lived access token | gcloud's own store | `gcloud auth list` | **Allowed:** standard API access with an OAuth bearer (`token_cmd`). |
| **GitHub** Copilot (Individual/Business) | `copilot login`, or `COPILOT_GITHUB_TOKEN` / `GH_TOKEN` = fine-grained PAT with "Copilot Requests"; `copilot -p -s` non-interactive | system keychain (OAuth) or the env token | [unverified] | **Allowed:** `copilot -p` as GitHub documents it. **Grey:** wrapping it as a model endpoint (no clause found either way; premium requests and abuse detection apply). **Forbidden in practice:** reverse-engineered proxies (`copilot-api` says "use responsibly to avoid account restrictions"). GitHub Models (the official PAT inference API) was retired 2026-07-30. |
| **Microsoft** Azure OpenAI [from memory, not fetched] | Entra ID: `az account get-access-token`, or device code with an own app registration | az's own store | `az account show` | **Allowed:** API billing; `token_cmd` now, native `oauth` (device code) later if wanted. |
| Others (Qwen Code, Kimi, Mistral Le Chat ...) | not researched | - | - | not offered until checked |

Rate limits: a cli_session spends **the same plan allowance as the owner's interactive use** (Claude 5-hour and
weekly limits, Codex plan credits, Copilot premium requests). kiko traffic and Claude Code sessions compete.

## 3. Design options compared

| | (a) cli_session (vendor CLI) | (b) native oauth in kiko | (c) api_key (today) | (d) token_cmd |
|---|---|---|---|---|
| ToS | allowed to grey (sec. 2); never forbidden as long as kiko does not touch tokens | forbidden for Claude/Gemini subscriptions; grey for Codex; fine for Entra ID | allowed | allowed |
| Security | best for secrets: kiko holds none; the CLI's store is the vendor's problem. Risk: Claude's store is a plain file on Windows | kiko becomes a token store + refresher: new attack surface | key in WCM / keyring | short-lived token in memory only |
| Robustness | breaks when the CLI changes flags or output; login ends on a date; needs the CLI installed | breaks when the vendor rotates client ids or blocks third-party clients | stable | stable, needs the CLI |
| Latency | a process start per request (seconds; measure in P1), no real streaming (cgw sends the full reply as SSE) | like (c) | lowest | like (c) + a cached token |
| Tool use | no native tool calls: CLI tools are switched off, tools are emulated by a JSON envelope (cgw) - good for chat and light tool loops, weak for heavy agent loops | native | native | native |
| Prompt caching, usage | whatever the CLI does internally; usage numbers from the CLI JSON | native | native | native |
| Stdlib only | yes (`subprocess`) | yes (`urllib`, `http.server` for the redirect), but it is code we must not write for subscriptions | yes | yes |

Decision: (a) for subscriptions, (d) for cloud accounts, (c) stays the default, (b) reserved and off.

## 4. How cli_session works

Each **session backend** is one account of one vendor CLI. P1 reuses the proven process model: kiko's
`BackendProcess` (docs/design/2026-11-28-kiko-runtime-lib.md, sec. 8) starts one gateway process per backend
(Claude: rex's `claude_cli_gateway.py`, unchanged) on its own loopback port with its own random bearer token. The
backend's models are ordinary model rows whose `api_base` is that port, so the request path, routing, billing
and ping in kiko do not change.

Child environment of a backend (and of every `status` / `login` / `logout` call), fixed by kiko:

* sets the account folder: `CLAUDE_CONFIG_DIR` / `CODEX_HOME` = `<kiko home>/sessions/<backend>/`;
* **removes** every variable that would silently replace the session with another credential or loop back into
  kiko: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_BASE_URL`,
  `CLAUDE_CODE_USE_BEDROCK/VERTEX/FOUNDRY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, `OPENAI_BASE_URL`, `GEMINI_API_KEY`,
  `GOOGLE_API_KEY`, `GH_TOKEN`, `GITHUB_TOKEN`, `COPILOT_GITHUB_TOKEN`, plus kiko's own secrets (as today).
  Reason: in every vendor's precedence an API key beats the login (Claude: `ANTHROPIC_API_KEY` is "always used"
  with `-p`), and the owner's Claude Code points `ANTHROPIC_BASE_URL` at kiko - a child inheriting it would call
  kiko again.
* kiko never offers `claude setup-token`: storing that token would be kiko holding a subscription credential.

Vendor adapters (one small table in code, data only):

| vendor | run (non-interactive, tools off) | status | login (visible console) | logout |
|---|---|---|---|---|
| claude | `claude -p --output-format json --tools "" ...` (cgw) | `claude auth status --text` | `claude auth login` | `claude auth logout` |
| codex (P2) | `codex exec --json --sandbox read-only` [check flags in P2] | `codex login status` | `codex login` (or `--device-auth`) | `codex logout` |
| copilot (P3, only if wanted) | `copilot -p -s --model X`, no `--allow-*` | [check in P3] | `copilot login` | [check in P3] |
| gemini | not offered (sec. 2) | - | - | - |

Each adapter row also carries `terms` (`allowed` / `grey`) and the URL of the vendor page; the tray shows the
grey notice once when a backend is created.

## 5. Data model (schema v13, only additions)

`models`: `auth_type TEXT` (NULL = `api_key`; `cli_session`, `token_cmd`; `oauth` reserved and refused) and
`backend TEXT` (name of a `session_backends` row, for cli_session and token_cmd).

New table `session_backends`:

| column | meaning |
|---|---|
| `name` (PK) | e.g. `claude-personal`, `claude-work` |
| `vendor` | `claude` / `codex` / `copilot` / `gcloud` / `az` |
| `profile` | `WORK` / `FREE` / `PERSONAL` (owner's security-profile idea) |
| `cli_path` | absolute path of the vendor CLI (found on PATH at creation, stored) |
| `account_dir` | `<kiko home>/sessions/<name>/` (cli_session only) |
| `port` | loopback port of the backend process (cli_session only) |
| `account_label`, `plan_label` | as printed by the status command (e.g. e-mail, "Max"); display only |
| `login_ends_at` | parsed from status (Claude: the earlier "Sign-in ends" date) |
| `status`, `status_at`, `status_error` | last check: `ok`, `not_logged_in`, `expired`, `expiring`, `cli_missing`, `cli_error`, `plan_limit`; error text redacted, max 200 chars |

What lives where:

| item | where |
|---|---|
| subscription session / refresh token | only in the vendor CLI's own store under `account_dir` (or its keychain). kiko never opens it; a test greps the code for the credential file names |
| backend bearer token (kiko <-> its backend process) | WCM / keyring `keystore:KIKO_BACKEND_<NAME>`; the model rows use it as `key_ref` (existing mechanism) |
| token_cmd output | kiko process memory only, cached until its expiry minus 5 min |
| everything else | DB rows above |

`account_dir` rules: on a local disk, never inside a synced or backed-up folder that leaves the machine; kiko's
export (XML/YAML/LiteLLM) and backup never include `sessions/`. Export writes a backend as vendor + profile + name
only; the LiteLLM export skips cli_session models with a loss note (LiteLLM cannot run them).

Multiple accounts: one backend row per account, own folder, own process, own port. Work and personal never share
a folder. A model belongs to exactly one backend; class fallback never crosses profiles (a WORK request never falls
back to a PERSONAL backend, and the reverse). When security profiles arrive, kiko starts only the backends of the
active profile.

## 6. Health, ping, logout

* **Status check** (cheap, no quota): run the adapter's status command with the backend's env, 15 s limit; at
  start, every 6 hours, before a ping and on the tray's "Check". Parse login state, account, end date.
* **Ping** of a cli_session model = status check first; when not `ok`, store that as the ping error
  (`not_logged_in: run Log in`, `expired`, `cli_missing: <path>`) without spending a prompt; else the usual minimal
  probe. A plan-limit reply from the CLI maps to `plan_limit` (not "model broken", the model stays enabled).
* **Doctor** codes (sec. 5 of the keys design, extended): `cli_missing`, `cli_not_logged_in`, `cli_login_expired`,
  `cli_login_expiring` (warning when the earlier end date is under 10 days), `cli_profile_mismatch`,
  `cli_plan_limit`, `backend_down` (process not answering).
* **Logout**: tray "Log out" runs the vendor logout in the backend env (the vendor revokes its token), then marks
  the backend `not_logged_in`. "Remove backend" stops the process, deletes the row and the WCM bearer token, and
  asks whether to delete `account_dir` too.
* Management API (loopback + token, like all `/kiko/v1/*`): `GET /kiko/v1/backends`, `POST /kiko/v1/backends`,
  `POST /kiko/v1/backends/{name}/status`, `POST .../logout`, `DELETE .../{name}`, and `GET .../{name}/login_command`
  which returns `{argv, env_set, env_unset}` with no secret in it - the **tray** opens the console, because the
  gateway may run without a desktop.

## 7. Tray UX (Add / Update model)

```
Authentication:  (o) API key   ( ) Subscription login (vendor CLI)   ( ) Cloud login (token command)

[Subscription login]
Backend:  [claude-personal  v]  [New...]
Status:   Logged in as p...@gmail.com (Max) - sign-in ends 2026-12-20        [Check]
          [Log in]  [Log out]
Note:     Uses your own Claude plan through the official claude CLI, for you only.
          It shares your plan's limits with Claude Code.
```

* "New..." asks vendor (only adapters present on PATH are enabled), name, profile; kiko creates the folder and row.
* "Log in" opens a **new visible console** the user controls, running the vendor login with the backend env:
  Windows `cmd /c start "kiko login: <name>" ...`; Linux the first of `x-terminal-emulator`, `konsole`,
  `gnome-terminal`, `xterm`; macOS `open -a Terminal` with a small script. Only on the user's click (no focus
  stealing otherwise). kiko never sees what is typed there. After the console closes, the tray runs "Check".
* The status line shows only what the CLI prints as account/plan/end date; no token, no token fragment, no hint.
* Grey vendors show their one-line note at creation; forbidden paths are simply not in the list.
* Models of a backend that is not `ok` show a red dot in the Ping column with the status text.

## 8. Plan

* **P1 (minimal, compliant):** schema v13; `session_backends` with vendor `claude` only; BackendProcess per backend
  with the env rules of sec. 4 (cgw unchanged); status parse of `claude auth status --text`; ping/doctor codes;
  management API; tk tray first (Auth selector, New/Log in/Check/Log out), native trays follow the presenter. Tests:
  env scrub (no API key or base URL reaches the child), no code path opens a credential file, status parser with
  recorded outputs, fake CLI for login/logout/expired, profile isolation. Measure and record per-request latency.
* **P2:** `codex` adapter: a small codex-exec gateway with the same contract as cgw (tool emulation: reuse cgw's code
  by import, not by copy; where it lives is decided in P2), `codex login status` parse,
  recommend `cli_auth_credentials_store = keyring`.
* **P3:** `token_cmd` (gcloud for Vertex, az for Azure OpenAI); Copilot adapter only on request.
* **Not planned:** native OAuth to any consumer subscription; Gemini CLI personal login; `setup-token` handling;
  reverse-engineered proxies. `oauth` stays reserved for Entra ID device code, on request.

Risks: vendor terms change (re-check the sec. 2 pages before each release; the adapter `terms` field can turn a
vendor off); CLI flag/output changes (startup `--help` probe as in cgw, recorded-output tests); plan limits eaten
by background traffic; Claude's plain-file store on Windows (folder under the user profile, never synced);
emulated tool calls are weaker than native ones for agent loops.

## 9. Questions for the owner

1. Work account: may a company Team seat be used through kiko as a cli_session at all, or is P1 personal accounts
   only? (ownership; Team falls under Commercial Terms and the employer's own rules)
2. Is it acceptable that kiko's traffic uses the same plan limits as your interactive Claude Code? (money)
3. Do you have or plan a ChatGPT plan, so that P2 (Codex) is worth doing? (money / scope)
4. Gemini: stay on the API key and drop subscription login for Google? (scope)
5. Copilot: wanted at all? (scope)

## Sources

* Anthropic, Claude Code "Legal and compliance" (authentication and credential use, offering Claude Code in
  products) - https://code.claude.com/docs/en/legal-and-compliance - accessed 2026-11-28 (no page date).
* Anthropic, Claude Code "Authentication" (storage, precedence, `auth status`, `setup-token`, `CLAUDE_CONFIG_DIR`) -
  https://code.claude.com/docs/en/authentication - accessed 2026-11-28 (no page date).
* Anthropic, Consumer Terms of Service (sec. 2 credential sharing, sec. 3.7 automated access), effective
  2025-10-08 - https://www.anthropic.com/legal/consumer-terms - accessed 2026-11-28.
* The Register, "Anthropic: No, absolutely not, you may not use third-party harnesses with Claude subs",
  2026-02-20 - https://www.theregister.com/2026/02/20/anthropic_clarifies_ban_third_party_claude_access -
  accessed 2026-11-28 (secondary; also reports the OpenAI employee endorsement for Codex).
* OpenAI, Codex "Authentication" - https://learn.chatgpt.com/docs/auth (redirect from
  https://developers.openai.com/codex/auth) - accessed 2026-11-28 (no page date).
* OpenAI, Codex "Non-interactive mode" - https://developers.openai.com/codex/noninteractive - search result
  summary only, accessed 2026-11-28 (flags to re-check in P2).
* OpenAI community thread on ToU and Codex bridges -
  https://community.openai.com/t/building-a-browser-to-codex-bridge-via-codex-mcp-server-tou-clarification-needed/1375345
  - search result summary, accessed 2026-11-28 (not an official statement).
* Google, "Gemini CLI: License, Terms of Service, and Privacy Notices", last updated 2026-04-10 -
  https://geminicli.com/docs/resources/tos-privacy - accessed 2026-11-28.
* Google AI developer forum, ban reports (unverified user posts), e.g.
  https://discuss.ai.google.dev/t/urgent-mass-403-tos-bans-on-gemini-api-antigravity-for-open-source-cli-users-paid-tier/124508
  - accessed 2026-11-28 via search.
* Google, Gemini CLI headless mode - https://geminicli.com/docs/cli/headless/ - search result summary, accessed
  2026-11-28.
* GitHub, "Running GitHub Copilot CLI programmatically" -
  https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/run-cli-programmatically - accessed
  2026-11-28; "Authenticating GitHub Copilot CLI" (token order, PAT "Copilot Requests") -
  https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli - search
  result summary, accessed 2026-11-28.
* GitHub, "GitHub Terms for Additional Products and Features", version effective 2026-08-27 -
  https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features - accessed
  2026-11-28.
* GitHub Models quickstart ("fully retired" 2026-07-30) - https://docs.github.com/en/github-models/quickstart -
  accessed 2026-11-28.
* copilot-api README (reverse-engineered proxy) - https://raw.githubusercontent.com/ericc-ch/copilot-api/master/README.md
  - search result summary, accessed 2026-11-28.
* kiko repo: docs/design/2026-11-28-kiko-models-keys-ping-exchange.md, docs/design/2026-11-28-kiko-runtime-lib.md,
  docs/research/2026-11-28-openai-format-only.md, docs/CLAUDE-CHAIN-WINDOWS.md; rex
  scripts/claude_cli_gateway.py (C:\private\rex) - read 2026-11-28.
