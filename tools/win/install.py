# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# LLM: Claude Sonnet 5.5, claude-opus-5-5
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""Portable installer.

    python -I tools/win/install.py kiko [--dest DIR] [--rex-src DIR] [--kikolib-wheel WHL] [--auth | --no-auth]
    python -I tools/win/install.py kikolib [--dest DIR]   (a stand-alone kikolib copy; kiko no longer needs it)
    python -I tools/win/install.py tray --zip win-kiko-tray.zip [--dest DIR] [--kiko DIR] [--autostart]
    python -I tools/win/install.py tray-tk [--dest DIR] [--kiko DIR]     (stdlib Tk 9 tray, no packages)
    python -I tools/win/install.py tray-py [--dest DIR] [--kiko DIR]     (pystray + Pillow in a private venv)

Uninstall: python -I <DIR>/uninstall.py [--purge]. Targets are functions registered in TARGETS;
add sisi the same way (a function (dest: Path) -> Installation).

The kiko target makes a private venv (<dest>/venv) with kikolib from PyPI (KIKOLIB_SPEC); without network it uses
a kikolib-*.whl next to this file, or the wheel named by --kikolib-wheel. --auth / --no-auth is stored in the
recorded kiko-chain.json; with neither option a reinstall keeps the mode of the install it replaces.
"""
import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

_CHAIN = "kiko_chain.py"
_TRAY_TK = "kiko tray (tk)"
_TRAY_PY = "kiko tray (python)"

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import portable  # noqa: E402
from kiko_target import (CHAIN_CONFIG, KIKOLIB_SPEC, VENV_DIR, chain_config,  # noqa: E402,F401
                         install_kikolib_venv, pip_install, prepare_kikolib, previous_auth, prove_bundle,
                         venv_python, version_in_range)


def git(*args: str) -> bytes:
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def archive_head(*paths: str) -> zipfile.ZipFile:
    """Files from git HEAD (not the working tree), as a zip."""
    return zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", "HEAD", *paths)))


def install_kikolib(dest: Path) -> "portable.Installation":
    commit = git("rev-parse", "HEAD").decode().strip()
    z = archive_head("gateway/kikolib", "gateway/tools/kikolib_manifest.py")
    prefix = "gateway/kikolib/"
    init = z.read(prefix + "__init__.py").decode("utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', init)
    inst = portable.Installation("kikolib", m.group(1) if m else "unknown", dest, "kiko-src", commit)
    try:
        inst.ensure_dirs("kikolib")
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith(prefix):
                continue
            inst.add_file("kikolib/" + info.filename[len(prefix):], z.read(info))
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "kikolib_manifest.py"
            script.write_bytes(z.read("gateway/tools/kikolib_manifest.py"))
            r = subprocess.run([sys.executable, "-I", str(script), "check", str(dest / "kikolib")],
                               capture_output=True, text=True)
        print(r.stdout.strip())
        if r.returncode:
            raise SystemExit("manifest check FAILED on the installed copy; rolled back")
    except BaseException:
        inst.rollback()
        raise
    return inst


def rex_show(rex: Path, path: str) -> bytes:
    """A file of the rex repo at git HEAD (the rex working tree is never read)."""
    r = subprocess.run(["git", "-C", str(rex), "show", f"HEAD:{path}"], capture_output=True)
    if r.returncode:
        raise SystemExit(f"{path} not in git HEAD of {rex}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def rex_cgw_files(rex: Path) -> dict:
    """scripts/cgw/*.py of the rex repo at git HEAD (the gateway package); {} for an old rex without it."""
    r = subprocess.run(["git", "-C", str(rex), "ls-tree", "--name-only", "HEAD", "scripts/cgw/"],
                       capture_output=True)
    if r.returncode:
        return {}
    names = [n for n in r.stdout.decode("utf-8", "replace").splitlines()
             if n.startswith("scripts/cgw/") and n.endswith(".py") and "/" not in n[len("scripts/cgw/"):]]
    return {n[len("scripts/"):]: rex_show(rex, n) for n in names}


def kiko_launchers(dest: Path) -> dict:
    """Generated launchers; they name the installing Python by absolute path (no PATH lookup)."""
    py, chain = sys.executable, dest / _CHAIN
    return {
        "kiko-chain.cmd": f'@echo off\r\n"{py}" -I "{chain}" %*\r\n',
        "kiko-chain-stop.cmd": f'@echo off\r\n"{py}" -I "{chain}" --stop\r\n',
    }


def gather_kiko(rex_src: Path | None) -> dict:
    """Every file of the kiko target, read into memory before the old install is touched: the rex gateway files
    (git HEAD of the rex repo) and the kiko-lite bundle built from git HEAD. Exits on a problem, nothing changed."""
    rex = Path(rex_src or Path.home() / "rex")
    files = {"gateway/scripts/claude_cli_gateway.py": rex_show(rex, "scripts/claude_cli_gateway.py")}
    for rel, data in rex_cgw_files(rex).items():  # {} with an old rex: the gateway is then one file
        files["gateway/scripts/" + rel] = data
    try:  # rex moved it to ai_runtime_rex/core/ (2026-11); older rex commits have runtimelib/
        files["gateway/runtimelib/procutil.py"] = rex_show(rex, "ai_runtime_rex/core/procutil.py")
    except SystemExit:  # NOSONAR rex_show exits when the file is missing: try the older path
        files["gateway/runtimelib/procutil.py"] = rex_show(rex, "runtimelib/procutil.py")
    sys.path.insert(0, str(REPO / "gateway" / "tools"))
    import kiko_lite_bundle  # noqa: E402
    with tempfile.TemporaryDirectory() as td:
        try:
            zpath = kiko_lite_bundle.build(Path(td))
        except kiko_lite_bundle.BundleError as e:
            raise SystemExit(f"kiko-lite bundle failed (nothing was changed): {e}")
        with zipfile.ZipFile(zpath) as z:
            version = z.read("VERSION").decode().split()[1] if "VERSION" in z.namelist() else "unknown"
            for info in z.infolist():
                n = info.filename
                # kikolib comes from PyPI into venv/; the bundle's own launchers are replaced by ours
                if not info.is_dir() and not n.startswith("kikolib/") and n not in ("kiko-lite", "kiko-lite.cmd"):
                    files["kiko-lite/" + n] = z.read(info)
    return {"version": version, "commit": git("rev-parse", "HEAD").decode().strip(), "files": files}


def install_kiko(dest: Path, gathered: dict, prepared: dict, auth: bool = True) -> "portable.Installation":
    """``gathered``: gather_kiko(); ``prepared``: the kikolib wheel proven by kiko_target.prepare_kikolib. Both are
    made before the old install is removed."""
    inst = portable.Installation("kiko", f"kiko-lite {gathered['version']}", dest, "kiko-src", gathered["commit"])
    try:
        # kiko-lite first, then the rex files, in the order gather_kiko read them (the record order of before)
        for name in sorted(gathered["files"], key=lambda n: not n.startswith("kiko-lite/")):
            inst.add_file(name, gathered["files"][name])
        inst.add_file(_CHAIN, (HERE / _CHAIN).read_bytes())
        for name, text in kiko_launchers(dest).items():
            inst.add_file(name, text.encode("utf-8"))
        inst.add_file(CHAIN_CONFIG, chain_config(auth))
        inst.add_tree(VENV_DIR)  # recorded first: a failed pip run is rolled back with it
        inst.extra["kikolib"] = install_kikolib_venv(dest / VENV_DIR, prepared)
    except BaseException:
        inst.rollback()
        raise
    return inst


def post_kiko(dest: Path) -> None:
    """Runtime data (not recorded): tokens and the database. Kept on reinstall, removed by --purge."""
    r = subprocess.run([sys.executable, "-I", str(dest / _CHAIN), "--init"],
                       capture_output=True, text=True)
    print((r.stdout + r.stderr).strip())
    if r.returncode:
        raise SystemExit("data init failed")


TRAY_EXE = "kiko-tray.exe"
TRAY_INI = "kiko-tray.ini"
STARTUP_SUBDIR = "Microsoft/Windows/Start Menu/Programs/Startup"  # relative to %APPDATA%


def tray_zip_files(zpath: Path) -> dict:
    """{relative name: bytes} of the CI artifact. Accepts the flat artifact zip (files at the root),
    the older artifact zip that wraps the inner win-kiko-tray.zip, and an inner zip with a single top folder (stripped). Unsafe names are refused."""
    z = zipfile.ZipFile(zpath)
    names = [i.filename for i in z.infolist() if not i.is_dir()]
    if not any(n.rsplit("/", 1)[-1] == TRAY_EXE for n in names):
        inner = [n for n in names if n.lower().endswith(".zip")]
        if len(inner) != 1:
            raise SystemExit(f"{zpath}: no {TRAY_EXE} and no single inner zip")
        z = zipfile.ZipFile(io.BytesIO(z.read(inner[0])))
        names = [i.filename for i in z.infolist() if not i.is_dir()]
    for n in names:
        parts = n.split("/")
        if n.startswith("/") or "\\" in n or ":" in n or ".." in parts or "" in parts:
            raise SystemExit(f"unsafe name in the zip: {n!r}")
    tops = {n.split("/", 1)[0] for n in names if "/" in n}
    strip = len(tops) == 1 and all("/" in n for n in names)
    files = {(n.split("/", 1)[1] if strip else n): z.read(n) for n in names}
    if TRAY_EXE not in files:
        raise SystemExit(f"{TRAY_EXE} not found in {zpath}")
    return files


def tray_ini_text(kiko: Path) -> str:
    """kiko-tray.ini: run mode (not --detach), so the tray's job owns the chain."""
    py, chain = sys.executable, kiko / _CHAIN
    return (f'command = "{py}" "{chain}"\r\n'
            f"port = 4000\r\n"
            f"token_file = {kiko / 'data' / 'api-token'}\r\n")


def autostart_command(kiko: Path, tray: Path) -> tuple:
    """(target, args) of the Startup shortcut: pythonw.exe has no console, so nothing flashes at logon. It starts
    the chain detached and then the tray."""
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    target = pyw if pyw.is_file() else py
    return target, f'-I "{kiko / _CHAIN}" --detach --then "{tray / TRAY_EXE}"'


def remove_old_startup(startup: Path) -> None:
    """Remove the older hand-made Startup entries (they would start a second chain and tray at logon)."""
    for name in ("kiko autostart.cmd", "kiko tray.lnk"):
        old = startup / name
        if old.is_file():
            old.unlink()
            print(f"removed the older Startup entry {old} (replaced by kiko autostart.lnk)")


def install_tray(dest: Path, zip_path: Path, kiko: Path | None = None,
                 autostart: bool = False) -> "portable.Installation":
    kiko = Path(kiko or dest.parent / "kiko")
    if not (kiko / portable.RECORD).is_file():
        raise SystemExit(f"kiko is not installed ({kiko}); run: install.py kiko")
    files = tray_zip_files(Path(zip_path))
    commit = git("rev-parse", "HEAD").decode().strip()
    inst = portable.Installation("kiko-tray", "win-ci " + portable.sha256_bytes(files[TRAY_EXE])[:12],
                                 dest, "kiko-src", commit)
    try:
        dest.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            if name != TRAY_INI:  # ours is written below
                inst.add_file(name, data)
        inst.add_file(TRAY_INI, tray_ini_text(kiko).encode("utf-8"))
        import winlnk
        import uninstall
        links = [(portable.SHORTCUT_SUBDIR + "/kiko tray.lnk", "kiko tray", dest / TRAY_EXE, "")]
        if autostart:
            remove_old_startup(uninstall.appdata_root() / STARTUP_SUBDIR)
            links.append((STARTUP_SUBDIR + "/kiko autostart.lnk", "kiko autostart (chain + tray, no console)",
                          *autostart_command(kiko, dest)))
        for rel, desc, target, args in links:
            res = winlnk.create_shortcut(uninstall.appdata_root() / rel, target, args, str(dest), desc)
            try:
                actual = Path(res["path"]).relative_to(uninstall.appdata_root()).as_posix()
            except ValueError:
                Path(res["path"]).unlink(missing_ok=True)  # created but cannot be recorded: do not leave it
                raise
            inst.add_shortcut(actual)
    except BaseException:
        inst.rollback()
        raise
    return inst

TRAY_VARIANTS = {  # install target -> (default folder, Start-menu name)
    "tray": ("kiko-tray", "kiko tray"),
    "tray-tk": ("kiko-tray-tk", _TRAY_TK),
    "tray-py": ("kiko-tray-py", _TRAY_PY),
}
REQUIREMENTS = "requirements.txt"


def other_trays(dest: Path) -> list[str]:
    """Other kiko tray variants installed next to dest (default folders); only one should run at a time."""
    found = []
    for folder, name in TRAY_VARIANTS.values():
        d = dest.parent / folder
        if d.resolve() != dest.resolve() and (d / portable.RECORD).is_file():
            found.append(f"{name} ({d})")
    return found


def warn_other_trays(dest: Path) -> None:
    for o in other_trays(dest):
        print(f"WARNING: another kiko tray is installed: {o}. Run only one tray at a time "
              f"(its own uninstall.py removes it); continuing anyway.")


def repo_py_files(prefix: str) -> dict:
    """{name: bytes} of the *.py files directly in <prefix> at git HEAD (no sub-folders, so no tests)."""
    z = archive_head(prefix)
    pre = prefix.rstrip("/") + "/"
    return {i.filename[len(pre):]: z.read(i) for i in z.infolist()
            if not i.is_dir() and i.filename.startswith(pre) and "/" not in i.filename[len(pre):]
            and i.filename.endswith(".py")}


def pythonw() -> Path:
    """pythonw.exe next to the running Python (no console window); the python itself elsewhere."""
    w = Path(sys.executable).with_name("pythonw.exe")
    return w if w.is_file() else Path(sys.executable)


def add_start_menu_link(inst: "portable.Installation", name: str, target: Path, args: str, workdir: Path,
                        desc: str) -> None:
    import winlnk
    import uninstall
    res = winlnk.create_shortcut(uninstall.appdata_root() / portable.SHORTCUT_SUBDIR / f"{name}.lnk",
                                 target, args, str(workdir), desc)
    try:
        actual = Path(res["path"]).relative_to(uninstall.appdata_root()).as_posix()
    except ValueError:
        Path(res["path"]).unlink(missing_ok=True)  # created but cannot be recorded: do not leave it
        raise
    inst.add_shortcut(actual)


def tray_ini_text_variant(kiko: Path) -> str:
    """kiko-tray.ini of the tk/python variants: python + chain script (Start runs the chain script in run mode as a child, Stop = --stop)."""
    return (f'python = "{sys.executable}"\r\nchain = "{kiko / _CHAIN}"\r\n'
            f"port = 4000\r\ntoken_file = {kiko / 'data' / 'api-token'}\r\n")


def stage_tray(inst: "portable.Installation", kiko: Path, launcher_src: str, launcher_name: str,
               package_src: str, package_dir: str) -> None:
    """Common files of the tk and python variants: package folder, shared core, launcher, ini."""
    core = archive_head("tray/wincore").read("tray/wincore/kiko_tray_core.py")
    launcher = archive_head(launcher_src.rsplit("/", 1)[0]).read(launcher_src)
    inst.dest.mkdir(parents=True, exist_ok=True)
    inst.ensure_dirs(package_dir)
    for name, data in repo_py_files(package_src).items():
        if name != "launcher.py":
            inst.add_file(f"{package_dir}/{name}", data)
    inst.add_file("kiko_tray_core.py", core)
    inst.add_file(launcher_name, launcher)
    inst.add_file("kiko-tray.ini", tray_ini_text_variant(kiko).encode("utf-8"))


def need_kiko(dest: Path, kiko: Path | None) -> Path:
    kiko = Path(kiko or dest.parent / "kiko")
    if not (kiko / portable.RECORD).is_file():
        raise SystemExit(f"kiko is not installed ({kiko}); run: install.py kiko")
    return kiko


def install_tray_tk(dest: Path, kiko: Path | None = None) -> "portable.Installation":
    kiko = need_kiko(dest, kiko)
    warn_other_trays(dest)
    commit = git("rev-parse", "HEAD").decode().strip()
    inst = portable.Installation("kiko-tray-tk", "tk " + sys.version.split()[0], dest, "kiko-src", commit)
    try:
        stage_tray(inst, kiko, "tray/tk/launcher.py", "kiko_tray_tk.pyw", "tray/tk", "kiko_tk")
        add_start_menu_link(inst, _TRAY_TK, pythonw(), f'-I "{dest / "kiko_tray_tk.pyw"}"', dest,
                            _TRAY_TK)
    except BaseException:
        inst.rollback()
        raise
    return inst


def create_venv(venv: Path, requirements: Path) -> None:
    """Private venv with the pinned packages from PyPI. Never touches the system Python; no pip cache is left."""
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    r = pip_install(venv_python(venv), "-r", str(requirements))
    if r.returncode:
        raise SystemExit("pip install into the private venv failed:\n" + (r.stdout + r.stderr)[-2000:])


def install_tray_py(dest: Path, kiko: Path | None = None) -> "portable.Installation":
    kiko = need_kiko(dest, kiko)
    warn_other_trays(dest)
    commit = git("rev-parse", "HEAD").decode().strip()
    inst = portable.Installation("kiko-tray-py", "python-pystray", dest, "kiko-src", commit)
    try:
        stage_tray(inst, kiko, "tray/python/launcher.py", "kiko_tray_py.pyw", "tray/python", "tray")
        inst.add_file(REQUIREMENTS, archive_head("tray/python").read("tray/python/" + REQUIREMENTS))
        inst.add_tree(VENV_DIR)  # recorded first: a failed pip run is rolled back with it
        print("creating the private venv and installing pystray + Pillow from PyPI (needs network) ...")
        create_venv(dest / VENV_DIR, dest / REQUIREMENTS)
        vw = dest / VENV_DIR / "Scripts" / "pythonw.exe"
        add_start_menu_link(inst, _TRAY_PY, vw if vw.is_file() else pythonw(),
                            f'-I "{dest / "kiko_tray_py.pyw"}"', dest, _TRAY_PY)
    except BaseException:
        inst.rollback()
        raise
    return inst


TARGETS = {"kikolib": install_kikolib, "kiko": install_kiko, "tray": install_tray,
           "tray-tk": install_tray_tk, "tray-py": install_tray_py}
POST = {"kiko": post_kiko}


def resolve_auth(option: bool | None, dest: Path) -> bool:
    """--auth / --no-auth, else the mode of the install being replaced, else on. Printed."""
    old = previous_auth(dest) if option is None else option
    auth = True if old is None else old
    print(f"auth: {'on (clients need the master key)' if auth else 'off (home mode, --no-auth)'}")
    return auth


def add_kiko_options(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--rex-src", help="rex repo for the gateway files (kiko target; default ~/rex)")
    ap.add_argument("--kikolib-wheel", help="kiko target: install kikolib from this wheel (offline), not PyPI")
    auth = ap.add_mutually_exclusive_group()
    auth.add_argument("--auth", dest="auth", action="store_const", const=True,
                      help="kiko target: clients need the master key (default for a new install)")
    auth.add_argument("--no-auth", dest="auth", action="store_const", const=False,
                      help="kiko target: home mode, kiko-lite takes requests without a client key")


def parse_args(argv):
    ap = argparse.ArgumentParser(prog="install.py")
    ap.add_argument("target", choices=sorted(TARGETS))
    ap.add_argument("--dest", help="app folder (default ~/apps/<target>)")
    add_kiko_options(ap)
    ap.add_argument("--zip", help="win-kiko-tray.zip from CI (tray target; the artifact zip is accepted too)")
    ap.add_argument("--kiko", help="installed kiko folder (tray targets; default <dest>/../kiko)")
    ap.add_argument("--autostart", action="store_true", help="tray target: also add a silent Startup shortcut (chain + tray)")
    a = ap.parse_args(argv)
    if a.target == "tray" and not a.zip:
        ap.error("tray needs --zip FILE")
    return a


def remove_old(dest: Path) -> bool:
    """Uninstall the install in dest (data kept) after the same check as verify; False = abort, nothing touched
    (or the old install could not be removed cleanly)."""
    if (dest / portable.RECORD).exists():
        # check first: a modified file must abort before anything is removed
        try:
            old = portable.verify(dest)
        except (OSError, ValueError, KeyError, AttributeError) as ex:
            print(f"cannot read the old install record ({ex}); aborting, nothing touched")
            return False
        changed = [p for p in old if p.startswith(("changed:", "unsafe path:", "no sha256:"))]
        if changed:
            print("old install has modified or unsafe entries; aborting, nothing touched:\n" + "\n".join(changed))
            return False
        print(f"existing install in {dest}: removing it first (data kept)")
        if portable.uninstall(dest) != 0:
            print("could not remove the old install cleanly; aborting")
            return False
    elif dest.exists() and any(c.name not in ("data", "logs") for c in dest.iterdir()):
        print(f"{dest} exists, is not empty and has no install record; aborting")
        return False
    return True


def install_target(a, dest: Path, prep: dict) -> int:
    if not remove_old(dest):
        return 1
    if a.target == "kiko":
        inst = install_kiko(dest, prep["files"], prep["kikolib"], prep["auth"])
    elif a.target == "tray":
        inst = install_tray(dest, Path(a.zip), Path(a.kiko).resolve() if a.kiko else None, a.autostart)
    elif a.target in ("tray-tk", "tray-py"):
        inst = TARGETS[a.target](dest, Path(a.kiko).resolve() if a.kiko else None)
    else:
        inst = TARGETS[a.target](dest)
    try:
        rec = inst.finish()
        problems = portable.verify(dest)
    except BaseException:
        inst.rollback()
        raise
    if problems:
        print("\n".join(problems))
        inst.rollback()
        return 1
    if a.target in POST:
        POST[a.target](dest)
    print(f"installed {inst.app} {inst.version} -> {dest}\nrecord: {rec}")
    return 0


def main(argv=None) -> int:
    a = parse_args(argv)
    dest = Path(a.dest) if a.dest else portable.default_dest(TRAY_VARIANTS.get(a.target, (a.target,))[0])
    dest = dest.resolve()
    prep = {}
    with tempfile.TemporaryDirectory(prefix="kiko-install-") as work:
        if a.target == "kiko":  # everything that can fail for want of network happens before the old install goes
            prep["auth"] = resolve_auth(a.auth, dest)
            prep["files"] = gather_kiko(Path(a.rex_src) if a.rex_src else None)
            prep["kikolib"] = prepare_kikolib(Path(a.kikolib_wheel).resolve() if a.kikolib_wheel else None,
                                              Path(work))
            prove_bundle(Path(work), prep["files"]["files"])  # the bundle must import on that kikolib: else nothing changes
        return install_target(a, dest, prep)


if __name__ == "__main__":
    sys.exit(main())
