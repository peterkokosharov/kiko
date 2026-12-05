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
       the reviewer made them), Cargo.toml's [lints*]/[profile.*] part unchanged, no build=/rustflags/[patch]/[replace];
    2. no commit after the newest reviewer "KIT:" commit (subject starts "KIT:", no executor trailer; else the
       base = the newest commit whose SUBJECT is exactly "KIT: rust-lib start", else the S00 kit commit) touches a
       kit path or the protected part of Cargo.toml. Only that range: the commits before it were judged at the
       reviewer's last KIT: commit, and a file frozen there (e.g. the step's gNN.sh) was rightly written by an
       earlier executor commit;
    3. every commit in that range: author AND committer = OWNER, subject "SNN: tests|code|review
       fix|question ...", trailer "AI-Models: openai/gpt-5.4", no merges, gate-script edits only as allowed, files
       by kind: tests commits only under rust/tests/ or gateway/tests/, question commits only under
       rust/questions/, code commits nothing under rust/tests/ or gateway/tests/.
  Executor mode is a guide for the implementer; the trust anchor is the reviewer mode below.
  reviewer (trust anchor; the reviewer keeps KIT_BASE outside the executor's repo and runs THE KIT_BASE COPY of
  this script, never the one in the executor's tree):
    git -C REPO show KIT_BASE:rust/lib-kit/tools/check_kit.py > ck.py
    python3 -I ck.py --reviewer KIT_BASE --repo REPO [--head REF]
    checks KIT_BASE is an ancestor of HEAD; NO commit in KIT_BASE..HEAD touches a kit path (`git log` per commit,
    so a kit edit that a later commit reverts is still RED); the end-to-end diff of the kit paths is empty; the
    protected part of Cargo.toml is unchanged in every single commit; no "KIT:" subject, no merge in
    KIT_BASE..HEAD; every commit there as in 3. It also lists which commit's CI run must be RED (SNN: tests) or
    GREEN and the `gh run list` command that shows them.
Opus only, after a reviewed kit change:  python3 -I lib-kit/tools/check_kit.py --update
Opus only, at a step's ACCEPT (freeze the files the step added, H3):
    python3 -I lib-kit/tools/check_kit.py --freeze rust/tests/gates/g01.sh rust/tests/py/test_g01_ws.py ...
    adds those files (repo-root relative; a folder = every file below it) to KIT.sha256; commit with "KIT:".
Opus only, in the "KIT: rust-lib start" commit:  python3 -I lib-kit/tools/check_kit.py --freeze-start
    freezes every tracked file under the N17 folders rust/tests/ and gateway/tests/kiko/ (not tests/gates/, the
    step skeletons, and not conftest.py, which N17 lets grow), so the per-commit kit check enforces N17 too.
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
S00_SUBJECT = "S00: lib kit for kikolib/rexlib on the Rust kernel (handoff, steps, rules, budgets, gates)"
OWNER = "Peter Kokosharov <peter.kokosharov@gmail.com>"
EXECUTOR_TRAILER = "openai/gpt-5.4"
SUBJECT_RE = re.compile(r"^S(\d\d): (tests|code|review fix|question)( |$)")
GATE_RE = re.compile(r"^rust/tests/gates/g(\d\d)\.sh$")
CARGO = "rust/Cargo.toml"
CARGO_PROTECTED = ("[lints", "[profile")     # every [profile.*] (dev, test, bench too) is kit
CARGO_BANNED = re.compile(r"^\s*(build\s*=|rustflags|cargo-features|\[target\.|\[patch\b|\[replace\b)", re.M)
START_SUBJECT = "KIT: rust-lib start"          # the reviewer's first commit on rust-lib (HANDOFF.md 1); exact subject
# --freeze-start: the N17 test folders (check_rules.py); not gates/ (step skeletons, frozen at each ACCEPT) nor the
# kit folders golden/ and lib/ (already kit). The rest of gateway/tests/ (thousands of gateway files) stays out.
START_FREEZE = ("rust/tests", "gateway/tests/kiko")
START_FREEZE_NOT = ("rust/tests/gates/", "rust/tests/golden/", "rust/tests/lib/")
# L2: which files each executor commit kind may touch (repo-root relative prefixes).
TEST_DIRS = ("rust/tests/", "gateway/tests/")
QUESTION_DIR = "rust/questions/"
# Kit paths, relative to the repo root. A folder means everything below it. Plus every file listed in KIT.sha256
# (accepted gates, frozen tests/data goldens). Paths that must not exist at all (unless the reviewer makes them):
# build scripts, cargo config and tool config files that could switch lints or tests off.
KIT_DIRS = (
    "rust/lib-kit", "rust/tests/golden", "rust/tests/lib", "rust/container", "rust/service", "rust/tools", ".github",
)
KIT_FILES = (
    "rust/docs/PLAN.md", "rust/docs/PLAN-LIB.md", "rust/docs/RULES.md", "rust/docs/HOME-RUN.md",
    "rust/docs/READING-GUIDE.md", "rust/include/kiko_kernel.h", "rust/tests/mock_upstream.py",
    "rust/tests/curl/lib.sh", "rust/tests/py/kktest.py", "rust/tests/py/test_s01_abi.py", "rust/LICENSE",
    "rust/clippy.toml", "gateway/tests/kiko/test_kikolib_stdlib_only.py",
)
FORBIDDEN = (
    "rust/build.rs", "rust/.cargo", ".cargo", "rust/.clippy.toml", "rust/rustfmt.toml", "rust/.rustfmt.toml",
    "rust/rust-toolchain", "rust/rust-toolchain.toml",
)
# All of .github/ is kit (H4). The implementer writes its CI matrix (S12) as rust/ci/kernel.yml (the executor token
# has no Workflows permission); at the S12 ACCEPT the reviewer copies it to .github/workflows/kernel.yml in a "KIT:"
# commit. It may not call itself kernel-gates (the reviewer's evidence workflow).
OWN_CI = "rust/ci/kernel.yml"
OWN_CI_BAD = re.compile(r"^\s*name\s*:\s*[\"']?kernel-gates\b", re.M)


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
    return sorted(names)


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
        bad.append(f"{CARGO}: build=, rustflags, cargo-features, [target.*], [patch], [replace] not allowed (kit)")
    own = REPO / OWN_CI
    if own.is_file() and OWN_CI_BAD.search(own.read_text(encoding="utf-8", errors="replace")):
        bad.append(f"{OWN_CI} may not be named kernel-gates (that name is the kit's evidence workflow)")
    return bad


def _by_subject(repo: Path, rng: str, subject: str) -> list[str]:
    """Shas in rng (newest first) whose SUBJECT is exactly `subject`; the phrase in a message body never counts."""
    rows = (ln.split(" ", 1) for ln in _git("log", "--format=%H %s", rng, repo=repo).splitlines())
    return [r[0] for r in rows if len(r) == 2 and r[1] == subject]


def _s00(repo: Path, head: str) -> str:
    """The newest 'KIT: rust-lib start' commit after the S00 kit commit, else the S00 commit, else ''."""
    out = _by_subject(repo, head, S00_SUBJECT)
    if not out:
        return ""
    start = _by_subject(repo, f"{out[-1]}..{head}", START_SUBJECT)
    return start[0] if start else out[-1]


def _last_kit(repo: Path, base: str, head: str) -> str:
    """The newest reviewer commit after base (subject starts 'KIT:', no executor trailer), else base."""
    fmt = "%H%x1f%s%x1f%(trailers:key=AI-Models,valueonly,separator=%x2c)%x1e"
    for rec in _git("log", f"--format={fmt}", f"{base}..{head}", repo=repo).split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) == 3 and parts[1].startswith("KIT:") and EXECUTOR_TRAILER not in parts[2]:
            return parts[0]
    return base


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
        bad += _kind_files(tag, kind, c["files"])
    return bad


def _kind_files(tag: str, kind: str, files: list[str]) -> list[str]:
    """L2: tests commits only touch test folders, question commits only rust/questions/, code commits no tests."""
    if kind == "tests":
        return [f"files {tag}: a tests commit may touch only {', '.join(TEST_DIRS)}: {f}" for f in files
                if not f.startswith(TEST_DIRS)]
    if kind == "question":
        return [f"files {tag}: a question commit may touch only {QUESTION_DIR}: {f}" for f in files
                if not f.startswith(QUESTION_DIR)]
    if kind == "code":
        return [f"files {tag}: a code commit may not add, change or delete tests ({f}); tests go in the tests "
                f"commit, a wrong test in a review fix" for f in files if f.startswith(TEST_DIRS)]
    return []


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
    if plan:
        plan.append("CI: gh run list --workflow kernel-gates.yml --branch rust-lib --limit 100 "
                    "--json headSha,conclusion,url   (a commit without a run = REJECT)")
    return plan


def _check_history(rows: list[tuple[str, str]]) -> list[str]:
    try:
        base = _s00(REPO, "HEAD")
        if not base:
            return ["S00 kit commit not found in history (run inside the kiko git checkout)"]
        # B1: only after the reviewer's newest KIT: commit. Its freeze lists files (gNN.sh, tests) that earlier,
        # accepted executor commits rightly wrote; judging those commits against the new list made every later
        # gate RED.
        last_kit = _last_kit(REPO, base, "HEAD")
        specs = pathspecs([n for _, n in rows])
        log = _git("log", "--format=%h %s", f"{last_kit}..HEAD", "--", *specs)
        bad = [f"commit after the last reviewer KIT: commit touches kit files: {ln}" for ln in log.splitlines() if ln]
        log = _git("log", "--format=%h %s", f"{last_kit}..HEAD", "--", CARGO)
        bad += [f"commit changes the protected part of {CARGO}: {ln}" for ln in log.splitlines()
                if ln and _cargo_changed(ln.split(" ", 1)[0], REPO)]
        tests_seen = _tests_before(REPO, last_kit)
        return bad + check_commits(_commits(REPO, f"{last_kit}..HEAD"), tests_seen)
    except (OSError, RuntimeError) as exc:
        return [f"git not usable: {exc}"]


def _cargo_changed(sha: str, repo: Path) -> bool:
    """Cargo.toml is shared (the implementer adds features and crates); only its protected part is kit."""
    old = _git("show", f"{sha}^:{CARGO}", repo=repo, check=False).encode("utf-8")
    new = _git("show", f"{sha}:{CARGO}", repo=repo, check=False).encode("utf-8")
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
        # C1: per commit, so an edit that a later commit reverts (end-to-end diff empty) is still caught
        log = _git("log", "--format=%h %s", "--no-renames", f"{base}..{head}", "--", *specs, repo=repo)
        bad += [f"commit touches a kit path (even if reverted later): {ln}" for ln in log.splitlines() if ln]
        log = _git("log", "--format=%h %s", f"{base}..{head}", "--", CARGO, repo=repo)
        bad += [f"commit changes the protected part of {CARGO} or adds a banned key: {ln}"
                for ln in log.splitlines() if ln and _cargo_changed(ln.split(" ", 1)[0], repo)]
        old = _git("show", f"{base}:{CARGO}", repo=repo).encode("utf-8")
        new = _git("show", f"{head}:{CARGO}", repo=repo).encode("utf-8")
        if _sha(old, CARGO) != _sha(new, CARGO):
            bad.append(f"{CARGO}: [lints*]/[profile.*] part changed since KIT_BASE")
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


def _freeze(rows: list[tuple[str, str]], paths: list[str]) -> int:
    """H3: add the files a step added (accepted gate, tests, goldens) to KIT.sha256, so they become kit."""
    names = set()
    for raw in paths:
        p = (REPO / raw).resolve()
        if not p.exists() or REPO.resolve() not in p.parents:
            print(f"--freeze: {raw} does not exist inside the repo")
            return 2
        names.update([p.relative_to(REPO.resolve()).as_posix()] if p.is_file() else
                     [q.relative_to(REPO.resolve()).as_posix() for q in p.rglob("*") if q.is_file() and not _skip(q)])
    listed = dict((name, digest) for digest, name in rows)
    listed.update({n: _sha((REPO / n).read_bytes(), n) for n in names})
    text = (REPO / LIST).read_text(encoding="utf-8")
    head = [ln for ln in text.splitlines() if ln.startswith("#")]
    body = [f"{d}  {n}" for n, d in sorted(listed.items())]
    (REPO / LIST).write_text("\n".join(head + body) + "\n", encoding="utf-8", newline="\n")
    print(f"KIT: froze {len(names)} files ({len(body)} listed); commit with a subject starting 'KIT:'")
    return 0


def _start_files() -> list[str]:
    """Every tracked file under the test folders at the start commit, except gate skeletons and conftest.py."""
    out = _git("ls-files", "-z", "--", *START_FREEZE).split("\0")
    return [n for n in out if n and not n.startswith(START_FREEZE_NOT) and Path(n).name != "conftest.py"
            and not _skip(Path(n))]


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
    if args[:1] == ["--freeze"] and len(args) > 1:
        return _freeze(rows, args[1:])
    if args == ["--freeze-start"]:
        return _freeze(rows, _start_files())
    if args:
        print("usage: check_kit.py | --update | --freeze PATH... | --freeze-start | --reviewer KIT_BASE [--repo PATH] [--head REF]")
        return 2
    bad = _check_disk(rows) + _check_history(rows)
    for line in bad:
        print(f"RED: kit {line}")
    print("KIT: CHANGED" if bad else f"KIT: OK ({len(rows)} files)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
