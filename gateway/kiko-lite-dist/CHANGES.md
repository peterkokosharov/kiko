# kiko-lite changes

## 0.4.0 - first PyPI release

New distribution `kiko-lite` (import `kiko_runtime_lib` public, `kiko_lite` internal), depends on
`kikolib>=0.3.2,<0.4`. New: `run(**config_fields)`, `Server.wait()` that Ctrl+C can interrupt on Windows, a
version line in the start banner. The gateway code itself is unchanged.
