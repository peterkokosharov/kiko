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

Before: version bumped in `gateway/kikolib/__init__.py`, a `CHANGES.md` entry, `python gateway/tools/kikolib_manifest.py write`,
tests green, committed, and `main` pushed.

The release itself is one tag push (the tag must equal `kikolib.__version__`, else the workflow stops):

```
git tag kikolib-v0.3.1 && git push origin kikolib-v0.3.1
```

Then watch **Actions -> kikolib-pypi** on GitHub: the build, the Python 3.11 check, then the upload waits for
your approval; when green, https://pypi.org/project/kikolib/ shows the
version. A version number can be uploaded only once; a fix needs a new version.

## Local dry run (no upload)

```
python -m venv ../kikolib-build && ../kikolib-build/Scripts/python -m pip install build==1.6.1 twine==7.0.0 hatchling==1.33.0
../kikolib-build/Scripts/python -m build --no-isolation gateway/kikolib --outdir ../kikolib-build/dist
../kikolib-build/Scripts/python -m twine check --strict ../kikolib-build/dist/*
```

(On Linux and macOS the venv uses `bin/` instead of `Scripts/`. Same pinned versions as the workflow.)

The workflow's tag and manifest checks also run in the normal test suite with the exact YAML commands:
`gateway/tests/kiko/test_kikolib_workflow.py`.
