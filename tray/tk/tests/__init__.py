"""Shared by the Tk tests: HAVE_TK says whether a Tk root can be opened here."""
import os
import sys

MAC_CI = sys.platform == "darwin" and bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"))
SKIP_REASON = ("Tk root hangs on the macOS GitHub runner (headless); investigate on a real Mac" if MAC_CI
               else "Tk cannot open a window here")


def _probe():
    if MAC_CI:  # never even try: tk.Tk() hangs there
        return False
    try:
        import tkinter
        tkinter.Tk().destroy()
        return True
    except Exception:  # no display / no Tk
        return False


HAVE_TK = _probe()
