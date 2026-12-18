# Publishing kikolib to PyPI

kikolib goes to PyPI as a zero-dependency package (`pip install kikolib`). GitHub Actions builds and uploads
it with PyPI Trusted Publishing (OIDC): no password or token is stored anywhere. Workflow:
`.github/workflows/kikolib-pypi.yml`. Packaging files: `gateway/kikolib/pyproject.toml`, `README-PYPI.md`,
`LICENSE`.

## One time, on pypi.org (about 3 minutes)

1. Log in at https://pypi.org (create the account if needed; turn on 2FA, PyPI requires it).
2. Open https://pypi.org/manage/account/publishing/ (user menu, top right -> **Your account** -> **Publishing**).
3. Under **Add a new pending publisher** pick the **GitHub** tab and fill in:
   - PyPI Project Name: `kikolib`
   - Owner: `peterkokosharov`
   - Repository name: `kiko`
   - Workflow name: `kikolib-pypi.yml`
   - Environment name: `pypi`
4. Click **Add**. The name is reserved for this workflow until the first upload creates the project.

## One time, on GitHub (required, about 2 minutes; do it before the first tag)

1. Repo **Settings -> Environments -> New environment**, name `pypi`, **Configure environment**.
2. **Required reviewers**: tick it and add yourself. Every upload then waits for one click of approval
   (Actions -> the run -> **Review deployments** -> **Approve and deploy**).
3. **Deployment branches and tags**: choose **Selected branches and tags** -> **Add deployment branch or tag
   rule** -> type **Tag**, pattern `kikolib-v*`. Only such tags can reach the upload step.
4. **Save protection rules**.

Without this environment GitHub would create it on the first run with no protection, and the upload would go
straight through from any tag the workflow accepts.

## Each release

Numbered checklist (0.5.0 was prepared with it; steps 1-8 are local, 9-11 are the owner's):

1. Version: `kikolib.__version__` in `gateway/kikolib/__init__.py` (the single source; pyproject reads it).
2. `gateway/kikolib/CHANGES.md` entry; README version line and the `kikolib-vX.Y.Z` tag mention in `README.md`.
3. Pins that follow the version: installer `KIKOLIB_SPEC` in `tools/win/kiko_target.py`, `gateway/kiko-lite-dist/pyproject.toml`
   dependency. `tools/run_tests.py` `KIKOLIB_PYPI` (the lite-pypi suite) pins the lowest version already on PyPI:
   leave it until the new version is uploaded, then move it to the new version.
4. `python gateway/tools/kikolib_manifest.py write`, then `check` (SHA256SUMS must cover every module incl. `logstore/`).
5. Tests (from `gateway/tests/kiko`): `python -m pytest -q test_kikolib_*.py test_code_shape.py test_no_threads.py test_thread_count.py`
   (covers logstore, manifest, stdlib-only, no-threads, workflow). Green.
6. Local dry run (next section): build sdist + wheel, `twine check --strict`, list the wheel (must contain every
   top-level module and `logstore/*.py`, plus README.md, CHANGES.md, LICENSE).
7. Fresh venv: `pip install --no-index <wheel>`, then `python -I -c "import kikolib, kikolib.logstore"` run from outside the
   repo, and `python -I -m kikolib.logstore.cli --app smoke where smoke.x` (prints a line, exit 0). Delete the venvs.
8. Commit, push `main`. Independent Opus audit of everything since the last tag; fix findings first.
9. Tag (owner): the tag must equal `kikolib.__version__`, else the workflow stops:

```
git tag kikolib-v0.5.0 && git push origin kikolib-v0.5.0
```

10. Watch **Actions -> kikolib-pypi** on GitHub: the build, the Python 3.11 check, then the upload waits for
    your approval (**Review deployments** -> **Approve and deploy**); when green, https://pypi.org/project/kikolib/ shows the
    version. A version number can be uploaded only once; a fix needs a new version. Manual fallback (no CI):
    `twine upload dist/kikolib-0.5.0*` with a PyPI API token.
11. After the upload: `pip install kikolib==0.5.0` in a clean venv and import `kikolib.logstore`; move `KIKOLIB_PYPI`
    in `tools/run_tests.py` to 0.5.0; check the installer and `kiko-lite` resolve it.

## Local dry run (no upload)

```
python -m venv ../kikolib-build && ../kikolib-build/Scripts/python -m pip install build==1.6.1 twine==7.0.0 hatchling==1.33.0
../kikolib-build/Scripts/python -m build --no-isolation gateway/kikolib --outdir ../kikolib-build/dist
../kikolib-build/Scripts/python -m twine check --strict ../kikolib-build/dist/*
```

(On Linux and macOS the venv uses `bin/` instead of `Scripts/`. Same pinned versions as the workflow.)

The workflow's tag and manifest checks also run in the normal test suite with the exact YAML commands:
`gateway/tests/kiko/test_kikolib_workflow.py`.
