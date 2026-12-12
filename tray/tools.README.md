# tray/tools (sidecar note: the folder itself is copied whole into the .deb, so no README inside it)

| File | What |
|---|---|
| `build-mint.sh`, `build-q4os.sh`, `build-plasma.sh`, `build-macos.sh`, `build-win10.ps1` | Build the tray for one platform (`build-q4os.sh` = tqt3 applet, then ctest if present) |
| `kiko` | Linux gateway lifecycle helper (`install`, `doctor`, ...) |
| `run-kiko.sh`, `setup-keys.sh`, `setup-models.sh`, `migrate-keys.sh` | Start the gateway; key and model setup |
| `make_icon.py` | Icon generator |

Run a build script from the repo root, for example `bash tray/tools/build-mint.sh`; green = the script ends with the
path of the built binary. Red: read the first error (missing packages are the usual cause). Not run by me (needs the target OS).
Open: `setup-keys.sh` hardcodes the author's key layout (see `tools.STATUS.md`).
