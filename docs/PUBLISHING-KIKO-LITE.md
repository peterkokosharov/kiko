<!-- SPDX-License-Identifier: MIT -->
<!-- Author: Peter Kokosharov <peter.kokosharov@gmail.com> -->
<!-- AI models: claude-sonnet-5-5 -->

# Publishing kiko-lite to PyPI

`kiko-lite` is the PyPI distribution of the gateway library (`pip install kiko-lite`; import `kiko_runtime_lib`,
`kiko_lite` is internal). It depends only on `kikolib>=0.3.2,<0.4`. Same method as kikolib
(`docs/PUBLISHING-KIKOLIB.md`): GitHub Actions with PyPI Trusted Publishing, no token stored.
Workflow: `.github/workflows/kiko-lite-pypi.yml`, triggered by a tag `kiko-lite-vX.Y.Z`.
Design: `docs/design/2026-12-04-lib-kiko.md`.

## One time, on pypi.org

1. Check that the name `kiko-lite` is free (https://pypi.org/project/kiko-lite/ must be a 404); if taken, the
   fallback is `kiko-gateway` (change `name` in `gateway/kiko-lite-dist/pyproject.toml` and the URL in the workflow).
2. https://pypi.org/manage/account/publishing/ -> **Add a new pending publisher** -> **GitHub**:
   project `kiko-lite`, owner `peterkokosharov`, repository `kiko`, workflow `kiko-lite-pypi.yml`, environment `pypi`.

## One time, on GitHub

The environment `pypi` already exists for kikolib (required reviewer). Add the tag rule `kiko-lite-v*` to its
**Deployment branches and tags** list next to `kikolib-v*`.

## Each release

Before: version bumped in `gateway/kiko_runtime_lib/__init__.py` (the single source), a `CHANGES.md` entry in
`gateway/kiko-lite-dist/`, tests green, committed, `main` pushed. If kikolib changed, kikolib is released first
(the range is `>=0.3.2,<0.4`). Then one tag push (the tag must equal the version, else the workflow stops):

```
git tag kiko-lite-v0.4.0 && git push origin kiko-lite-v0.4.0
```

Approve the deployment in Actions ("Review deployments"); a version can be uploaded only once.

## Local build and dry run (no upload)

The packages are not copied into git a second time: `gateway/tools/kiko_lite_dist.py` stages them with the files of
`gateway/kiko-lite-dist/` in a temp folder and builds there (sdist + wheel; the wheel holds only `kiko_lite` and
`kiko_runtime_lib`).

```
python -m venv ../kiko-lite-build && ../kiko-lite-build/Scripts/python -m pip install build==1.6.1 twine==7.0.0 hatchling==1.33.0
../kiko-lite-build/Scripts/python gateway/tools/kiko_lite_dist.py build --out ../kiko-lite-build/dist
../kiko-lite-build/Scripts/python -m twine check --strict ../kiko-lite-build/dist/*
```

(Linux and macOS: `bin/` instead of `Scripts/`.) The tag check, the staged tree and the README examples run in the
normal test suite: `gateway/tests/kiko/test_lib_kiko_e2e.py`.

## Consumers

The Windows install (`tools/win/install.py`), the .deb and the portable zip still take `kiko_lite` and
`kiko_runtime_lib` from the same package folders (no second copy). Switching `install.py` to
`pip install kiko-lite` is design step 7 and waits until the package is on PyPI.
