# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
#
# The "convict" image: Rust stable (clippy, rustfmt), the system libcurl the kernel links against, Python 3 for
# the ctypes tests (stdlib only), curl for the curl checks, binutils (readelf/nm) for the ABI checks, systemd's
# `systemd-analyze` for the unit check, tinyproxy (the egress allow-list) and OpenCode (the agents' client).
# Build (from this folder):  podman build --build-arg UID=$(id -u) -t kiko-rs-convict .
# NOT TESTED: written on a machine without Docker/Podman. Assumes an x86_64 or aarch64 Linux host.

FROM debian:bookworm-slim

ARG UID=1000

# python3 = 3.11 on bookworm (tomllib is there). systemd is installed only for `systemd-analyze verify`;
# it never runs as init in this container.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git build-essential pkg-config libcurl4-openssl-dev \
      python3 binutils file jq procps tinyproxy systemd \
 && rm -rf /var/lib/apt/lists/*

# Scripts the agents must not change: baked into the image, not taken from the work copy.
COPY convict-step convict-gate /usr/local/bin/
RUN chmod 0755 /usr/local/bin/convict-step /usr/local/bin/convict-gate

# Non-root user with the owner's uid, so files written into the work copy belong to the owner.
RUN useradd -m -u "${UID}" -s /bin/bash convict
USER convict
ENV PATH=/home/convict/.cargo/bin:/home/convict/.opencode/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

RUN curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable -c clippy,rustfmt \
 && rm -rf /home/convict/.cargo/registry/cache

# OpenCode (official install script, goes to ~/.opencode/bin). Config: permissions + the NVIDIA provider.
RUN curl -fsSL https://opencode.ai/install | bash
COPY --chown=convict opencode.json /home/convict/.config/opencode/opencode.json

WORKDIR /repo
CMD ["bash"]
