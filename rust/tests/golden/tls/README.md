<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Peter Kokosharov (see LICENSE) -->
<!-- AI models: claude-opus-5-5 -->

# tests/golden/tls - TEST-ONLY certificates (KIT-OWNED)

`test-ca.pem` is a self-signed test CA ("kiko-kernel TEST CA (do not trust)"); its private key was deleted
right after signing, so it can sign nothing else. `server.pem` + `server.key` are a server certificate for
`127.0.0.1` and `localhost` signed by that CA (EC P-256, valid until 2051).

**The key `server.key` is public and for tests only.** Never install `test-ca.pem` in a trust store, never use
these files outside the loopback tests (S02.1 CONNECT proxy to a local TLS mock, S07.2 `bundled-curl` with
`SSL_CERT_FILE=tests/golden/tls/test-ca.pem`; without it the same request must fail with `KK_ETLS`).

Made on 2026-12-05 with OpenSSL 3.5 (`openssl req -x509 ... -addext basicConstraints=critical,CA:TRUE`, then a
CSR for CN=127.0.0.1 signed with `subjectAltName=IP:127.0.0.1,DNS:localhost`, `extendedKeyUsage=serverAuth`).
Python's standard library cannot create certificates, so OpenSSL was used once; the tests need only Python's
`ssl` module to serve them.
