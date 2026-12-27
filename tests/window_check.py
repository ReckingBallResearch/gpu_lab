"""Opens the app's real window on this computer, looks inside it, and closes it. Not part of pytest, since it needs a screen:

    python tests/window_check.py
"""

import faulthandler
import sys
import threading
import time

import webview

from gpulab import cli, window

seen: dict = {}


def look() -> None:
    """Beside the open window: has the lab's page run in it? Its four layers are drawn by its own script."""
    opened = webview.windows[0]
    try:
        seen["loaded"] = opened.events.loaded.wait(40)
        for _ in range(40):
            seen["layers"] = opened.run_js("document.querySelectorAll('.layer').length")
            seen["machines"] = opened.run_js("document.body.innerText.includes('Demo laptop')")
            if seen["layers"] and seen["machines"]:
                break
            time.sleep(0.5)
    finally:
        opened.destroy()


if __name__ == "__main__":
    faulthandler.dump_traceback_later(110, exit=True)
    if not window.available():
        sys.exit("No window is available here")
    start = webview.start
    webview.start = lambda **given: start(look, **given)
    code = cli.main(["demo"])
    left = [t.name for t in threading.enumerate() if t.name == "lab"]
    print(f"web view: {webview.renderer}, seen: {seen}, exit: {code}, still running: {left}", flush=True)
    sys.exit(0 if code == 0 and not left and int(seen.get("layers") or 0) == 4 and seen.get("machines") else 1)
