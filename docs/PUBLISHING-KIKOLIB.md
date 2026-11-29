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

Optional, on GitHub: repo **Settings -> Environments -> New environment** `pypi`, and add yourself under
**Required reviewers**, so every upload waits for one click of approval. Without it GitHub creates the
environment on the first run and the upload goes straight through.

## Each release

Before: version bumped in `gateway/kikolib/__init__.py`, a `CHANGES.md` entry, `python gateway/tools/kikolib_manifest.py write`,
tests green, committed, and `main` pushed.

The release itself is one tag push (the tag must equal `kikolib.__version__`, else the workflow stops):

```
git tag kikolib-v0.3.1 && git push origin kikolib-v0.3.1
```

Then watch **Actions -> kikolib-pypi** on GitHub; when green, https://pypi.org/project/kikolib/ shows the
version. A version number can be uploaded only once; a fix needs a new version.

## Local dry run (no upload)

```
python -m venv ../kikolib-build && ../kikolib-build/Scripts/python -m pip install build twine
../kikolib-build/Scripts/python -m build gateway/kikolib --outdir ../kikolib-build/dist
../kikolib-build/Scripts/python -m twine check --strict ../kikolib-build/dist/*
```

(On Linux and macOS the venv uses `bin/` instead of `Scripts/`.)
