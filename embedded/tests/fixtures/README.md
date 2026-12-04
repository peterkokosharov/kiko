# Fixtures (sanitized)

Used by embedded/libkiko tests and mock replay.

Rules:
- No secrets, API keys, tokens, cookies, or real personal data.
- Keep filenames descriptive: `openai-chat-nonstream.request.json`, `openai-chat-nonstream.response.json`, `openai-chat-stream.sse`.
- Include headers/notes in a sibling `.meta.txt` when needed (status code, Retry-After, delay).

Suggested layout:
- `openai/`
- `gemini/`
- `errors/`
