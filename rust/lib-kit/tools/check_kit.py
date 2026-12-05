#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: claude-opus-5-5
"""Check that the kit is unchanged and that the history follows the hand-off rules. KIT-OWNED.

What and why: the implementer once measured against limits it had set itself, once claimed "verified" for checks
that never ran and once committed under another name. So the kit (plan, rules, budgets, gate runner, ABI header,
mock, goldens, CI gate workflow) is a set of paths nobody but the reviewer may change, and the history must show
who did what.

Two modes:
  executor (default, every gate runs it):  python3 -I lib-kit/tools/check_kit.py
    1. every file under a kit path is listed in lib-kit/KIT.sha256 with that sha256 (CRLF read as LF), nothing
       unlisted exists there (build.rs, .cargo/, rustfmt/clippy/toolchain files are kit paths: forbidden unless
       the reviewer made them), Cargo.toml's [lints*]/[profile.release] part unchanged, no build=/rustflags;
    2. every commit after the S00 kit commit that touches a kit path has a subject starting "KIT:";
    3. every commit after the newest "KIT:" commit: author AND committer = OWNER, subject "SNN: tests|code|review
       fix|question ...", trailer "AI-Models: openai/gpt-5.4", no merges, gate-script edits only as allowed.
  reviewer (trust anchor; the reviewer keeps KIT_BASE outside the executor's repo and runs THE KIT_BASE COPY of
  this script, never the one in the executor's tree):
    git -C REPO show KIT_BASE:rust/lib-kit/tools/check_kit.py > ck.py
    python3 -I ck.py --reviewer KIT_BASE --repo REPO [--head REF]
    checks KIT_BASE is an ancestor of HEAD; `git diff --stat KIT_BASE HEAD -- <kit pathspecs>` is empty (pathspecs
    from the KIT_BASE list); Cargo.toml protected part equal; no "KIT:" subject, no merge in KIT_BASE..HEAD; every
    commit there as in 3. It also lists which commit's CI run must be RED (SNN: tests) or GREEN.
Opus only, after a reviewed kit change:  python3 -I lib-kit/tools/check_kit.py --update
Last line: "KIT: OK ..." or "KIT: CHANGED"; exit 0 / 1. Standard library only.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
# the rust/ folder; a reviewer copy (ck.py) may sit anywhere, even in a shallow folder: it then uses --repo only
RUST = _HERE.parents[2] if len(_HERE.parents) > 2 else _HERE.parent
REPO = RUST.parent                                  # the kiko checkout
LIST = "rust/lib-kit/KIT.sha256"
S00_SUBJECT = "S00: lib kit for kikolib/rexlib on the Rust kernel"
OWNER = "Peter Kokosharov <peter.kokosharov@gmail.com>"
EXECUTOR_TRAILER = "openai/gpt-5.4"
SUBJECT_RE = re.compile(r"^S(\d\d): (tests|code|review fix|question)( |$)")
GATE_RE = re.compile(r"^rust/tests/gates/g(\d\d)\.sh$")
CARGO = "rust/Cargo.toml"
CARGO_PROTECTED = ("[lints", "[profile.release")
CARGO_BANNED = re.compile(r"^\s*(build\s*=|rustflags|cargo-features|\[target\.)", re.M)
# Kit paths, relative to the repo root. A folder means everything below it. Plus every file listed in KIT.sha256
# (accepted gates, frozen tests/data goldens). Paths that must not exist at all (unless the reviewer makes them):
# build scripts, cargo config and tool config files that could switch lints or tests off.
KIT_DIRS = (
    "rust/lib-kit", "rust/tests/golden", "rust/tests/lib", "rust/container", "rust/service", "rust/tools",
)
KIT_FILES = (
    "rust/docs/PLAN.md", "rust/docs/PLAN-LIB.md", "rust/docs/RULES.md", "rust/docs/HOME-RUN.md",
    "rust/docs/READING-GUIDE.md", "rust/include/kiko_kernel.h", "rust/tests/mock_upstream.py",
    "rust/tests/curl/lib.sh", "rust/tests/py/kktest.py", "rust/tests/py/test_s01_abi.py", "rust/LICENSE",
    "rust/clippy.toml", "gateway/tests/kiko/test_kikolib_stdlib_only.py", ".github/workflows/kernel-gates.yml",
)
FORBIDDEN = (
    "rust/build.rs", "rust/.cargo", ".cargo", "rust/.clippy.toml", "rust/rustfmt.toml", "rust/.rustfmt.toml",
    "rust/rust-toolchain", "rust/rust-toolchain.toml",
)
# CI workflows named kernel*.yml are kit, except kernel.yml, which the implementer writes in S12.
WORKFLOW_GLOB = ":(glob).github/workflows/kernel*.yml"
WORKFLOW_OWN = ":(exclude).github/workflows/kernel.yml"


def _git(*args: str, repo: Path = REPO, check: bool = True) -> str:
    out = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {out.stderr.strip()[:200]}")
    return out.stdout


def _norm(data: bytes, name: str) -> bytes:
    """Bytes with CRLF read as LF; for Cargo.toml only the protected sections."""
    data = data.replace(b"\r\n", b"\n")
    if name != CARGO:
        return data
    keep, on = [], False
    for line in data.decode("utf-8").split("\n"):
        if line.startswith("["):
            on = line.startswith(CARGO_PROTECTED)
        if on:
            keep.append(line)
    return "\n".join(keep).encode("utf-8")


def _sha(data: bytes, name: str) -> str:
    return hashlib.sha256(_norm(data, name)).hexdigest()


def _parse_list(text: str) -> list[tuple[str, str]]:
    rows = []
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split(None, 1)
            rows.append((digest, name.strip()))
    return rows


def pathspecs(listed: list[str]) -> list[str]:
    """Git pathspecs (repo root) of everything kit-owned; Cargo.toml is compared separately (shared file)."""
    names = set(KIT_DIRS) | set(KIT_FILES) | set(FORBIDDEN) | {n for n in listed if n != CARGO}
    return sorted(names) + [WORKFLOW_GLOB, WORKFLOW_OWN]


def _skip(p: Path) -> bool:
    return "__pycache__" in p.parts or p.suffix == ".pyc"


def _disk_files() -> list[str]:
    """Every file that exists under a kit path on disk (repo-root relative, posix)."""
    found = set()
    for name in KIT_DIRS + KIT_FILES + FORBIDDEN:
        p = REPO / name
        if p.is_file():
            found.add(name)
        elif p.is_dir():
            found.update(q.relative_to(REPO).as_posix() for q in p.rglob("*") if q.is_file() and not _skip(q))
    for q in (REPO / ".github" / "workflows").glob("kernel*.yml"):
        if q.name != "kernel.yml":
            found.add(q.relative_to(REPO).as_posix())
    return sorted(found)


def _check_disk(rows: list[tuple[str, str]]) -> list[str]:
    bad, listed = [], dict((name, digest) for digest, name in rows)
    for name, digest in listed.items():
        path = REPO / name
        if not path.is_file():
            bad.append(f"missing {name}")
        elif _sha(path.read_bytes(), name) != digest:
            bad.append(f"changed {name}")
    for name in _disk_files():
        if name not in listed and name != LIST:
            bad.append(f"unlisted file in a kit path: {name}")
    cargo = REPO / CARGO
    if cargo.is_file() and CARGO_BANNED.search(cargo.read_text(encoding="utf-8")):
        bad.append(f"{CARGO}: build=, rustflags, cargo-features or [target.*] is not allowed (kit)")
    return bad


def _s00(repo: Path, head: str) -> str:
    out = _git("log", "--format=%H", "-F", f"--grep={S00_SUBJECT}", head, repo=repo).split()
    return out[-1] if out else ""


def _commits(repo: Path, rng: str) -> list[dict]:
    """Commits of a range, oldest first: sha, parents, author, committer, subject, trailer values."""
    fmt = "%H%x1f%P%x1f%an <%ae>%x1f%cn <%ce>%x1f%s%x1f%(trailers:key=AI-Models,valueonly,separator=%x2c)%x1e"
    out = _git("log", "--reverse", f"--format={fmt}", rng, repo=repo)
    rows = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, parents, author, committer, subject, trailers = rec.split("\x1f")
        files = _git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "--no-renames", sha,
                     repo=repo).split()
        rows.append({"sha": sha, "parents": parents.split(), "author": author, "committer": committer,
                     "subject": subject, "trailers": [t.strip() for t in trailers.split(",") if t.strip()],
                     "files": files})
    return rows


def check_commits(commits: list[dict], tests_seen: set[str]) -> list[str]:
    """Rules for executor commits (HANDOFF.md 2, STEPS.md rules 1-2). tests_seen: steps with an earlier tests commit."""
    bad = []
    for c in commits:
        tag = f"{c['sha'][:10]} '{c['subject'][:60]}'"
        if len(c["parents"]) > 1:
            bad.append(f"merge commit {tag}")
        if c["author"] != OWNER or c["committer"] != OWNER:
            bad.append(f"identity {tag}: author '{c['author']}', committer '{c['committer']}' (must be {OWNER})")
        if c["subject"].startswith("KIT:"):
            bad.append(f"KIT: subject in executor range {tag}")
            continue
        m = SUBJECT_RE.match(c["subject"])
        if not m:
            bad.append(f"subject {tag}: must be 'SNN: tests|code|review fix|question ...'")
            continue
        if not c["trailers"] or set(c["trailers"]) != {EXECUTOR_TRAILER}:
            bad.append(f"trailer {tag}: needs exactly 'AI-Models: {EXECUTOR_TRAILER}', found {c['trailers']}")
        step, kind = m.group(1), m.group(2)
        if kind == "tests":
            tests_seen.add(step)
        if kind == "code" and step not in tests_seen:
            bad.append(f"order {tag}: 'S{step}: code' before any 'S{step}: tests' commit")
        for f in c["files"]:
            g = GATE_RE.match(f)
            if g and not (g.group(1) == step and kind in ("tests", "review fix")):
                bad.append(f"gate edit {tag}: {f} may change only in 'S{g.group(1)}: tests' or "
                           f"'S{g.group(1)}: review fix'")
    return bad


def _tests_before(repo: Path, rev: str) -> set[str]:
    out = _git("log", "--format=%s", rev, repo=repo)
    return {m.group(1) for s in out.splitlines() if (m := SUBJECT_RE.match(s)) and m.group(2) == "tests"}


def _ci_plan(commits: list[dict]) -> list[str]:
    plan = []
    for c in commits:
        m = SUBJECT_RE.match(c["subject"])
        if m:
            want = "RED (tests before code)" if m.group(2) == "tests" else (
                "any (question)" if m.group(2) == "question" else "GREEN")
            plan.append(f"CI: {c['sha'][:12]} S{m.group(1)} {m.group(2):<10} -> kernel-gates run must be {want}")
    return plan


def _check_history(rows: list[tuple[str, str]]) -> list[str]:
    try:
        base = _s00(REPO, "HEAD")
        if not base:
            return ["S00 kit commit not found in history (run inside the kiko git checkout)"]
        specs = pathspecs([n for _, n in rows])
        log = _git("log", "--format=%h %s", f"{base}..HEAD", "--", *specs)
        bad = [f"non-KIT commit touches kit files: {ln}" for ln in log.splitlines()
               if ln and not ln.split(" ", 1)[1].startswith("KIT:")]
        log = _git("log", "--format=%h %s", f"{base}..HEAD", "--", CARGO)
        bad += [f"non-KIT commit changes the protected part of {CARGO}: {ln}" for ln in log.splitlines()
                if ln and not ln.split(" ", 1)[1].startswith("KIT:") and _cargo_changed(ln.split(" ", 1)[0])]
        last_kit = _git("log", "-1", "--format=%H", "-E", "--grep=^KIT:", "HEAD").strip() or base
        tests_seen = _tests_before(REPO, last_kit)
        return bad + check_commits(_commits(REPO, f"{last_kit}..HEAD"), tests_seen)
    except (OSError, RuntimeError) as exc:
        return [f"git not usable: {exc}"]


def _cargo_changed(sha: str) -> bool:
    """Cargo.toml is shared (the implementer adds features and crates); only its protected part is kit."""
    old = _git("show", f"{sha}^:{CARGO}", check=False).encode("utf-8")
    new = _git("show", f"{sha}:{CARGO}", check=False).encode("utf-8")
    return _sha(old, CARGO) != _sha(new, CARGO) or bool(CARGO_BANNED.search(new.decode("utf-8")))


def reviewer(base: str, repo: Path, head: str) -> int:
    bad = []
    try:
        base = _git("rev-parse", "--verify", f"{base}^{{commit}}", repo=repo).strip()
        head = _git("rev-parse", "--verify", f"{head}^{{commit}}", repo=repo).strip()
        anc = subprocess.run(["git", "merge-base", "--is-ancestor", base, head], cwd=repo).returncode
        if anc != 0:
            print(f"RED: kit KIT_BASE {base[:12]} is not an ancestor of {head[:12]} (history rewritten?)")
            print("KIT: CHANGED")
            return 1
        rows = _parse_list(_git("show", f"{base}:{LIST}", repo=repo))
        specs = pathspecs([n for _, n in rows])
        stat = _git("diff", "--stat", "--no-renames", base, head, "--", *specs, repo=repo).strip()
        if stat:
            bad += [f"kit path changed since KIT_BASE: {ln.strip()}" for ln in stat.splitlines()]
        old = _git("show", f"{base}:{CARGO}", repo=repo).encode("utf-8")
        new = _git("show", f"{head}:{CARGO}", repo=repo).encode("utf-8")
        if _sha(old, CARGO) != _sha(new, CARGO):
            bad.append(f"{CARGO}: [lints*]/[profile.release] part changed since KIT_BASE")
        if CARGO_BANNED.search(new.decode("utf-8")) and not CARGO_BANNED.search(old.decode("utf-8")):
            bad.append(f"{CARGO}: build=, rustflags, cargo-features or [target.*] added")
        commits = _commits(repo, f"{base}..{head}")
        bad += check_commits(commits, _tests_before(repo, base))
    except (OSError, RuntimeError, ValueError) as exc:
        bad.append(f"git not usable: {exc}")
        commits = []
    for line in bad:
        print(f"RED: kit {line}")
    for line in _ci_plan(commits):
        print(line)
    print("KIT: CHANGED" if bad else f"KIT: OK (reviewer, {len(commits)} commits since {base[:12]})")
    return 1 if bad else 0


def _update(rows: list[tuple[str, str]]) -> None:
    text = (REPO / LIST).read_text(encoding="utf-8")
    head = [ln for ln in text.splitlines() if ln.startswith("#")]
    names = set(_disk_files()) | {n for _, n in rows if (REPO / n).is_file()} | {CARGO}
    names.discard(LIST)
    body = [f"{_sha((REPO / n).read_bytes(), n)}  {n}" for n in sorted(names)]
    (REPO / LIST).write_text("\n".join(head + body) + "\n", encoding="utf-8", newline="\n")
    print(f"KIT: list rewritten ({len(body)} files); commit it with a subject starting 'KIT:'")


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args[:1] == ["--reviewer"] and len(args) >= 2:
        opts = dict(zip(args[2::2], args[3::2]))
        if set(opts) - {"--repo", "--head"} or len(args) % 2:
            print("usage: check_kit.py --reviewer KIT_BASE [--repo PATH] [--head REF]")
            return 2
        repo = Path(opts.get("--repo") or _git("rev-parse", "--show-toplevel", repo=Path.cwd()).strip())
        return reviewer(args[1], repo, opts.get("--head", "HEAD"))
    rows = _parse_list((REPO / LIST).read_text(encoding="utf-8"))
    if args == ["--update"]:
        _update(rows)
        return 0
    if args:
        print("usage: check_kit.py | --update | --reviewer KIT_BASE [--repo PATH] [--head REF]")
        return 2
    bad = _check_disk(rows) + _check_history(rows)
    for line in bad:
        print(f"RED: kit {line}")
    print("KIT: CHANGED" if bad else f"KIT: OK ({len(rows)} files)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
