"""Screenshot the Hunt Companion UI with a MUTED headless Edge (never let tests make sound).

  venv\\Scripts\\python.exe tools\\ui_screenshot.py URL OUT.png [--tab Stats] [--size 1440x900] [--wait 4]

URL: a running app (port in %LOCALAPPDATA%\\HuntCompanion\\work\\_app\\app.port) or
`python -m hunt_companion app --no-window --port N` (that exits if the app window is already open - single instance).
--tab clicks the nav button with that exact text before the shot.
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

import websocket  # websocket-client (requirements-dev.txt): drives headless Edge over CDP

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("out")
ap.add_argument("--tab")
ap.add_argument("--size", default="1440x900")
ap.add_argument("--wait", type=float, default=4.0)
ap.add_argument("--port", type=int, default=9333)
ap.add_argument("--js", action="append", default=[],
                help="JS to run before the shot (repeatable; each followed by a short wait), e.g. clicking a button")
ap.add_argument("--js-wait", type=float, default=1.0)
a = ap.parse_args()
errors: list[str] = []


def same_page(target: str, want: str) -> bool:
    """Is this CDP target the page for URL? (Edge may add a trailing slash or a fragment.)"""
    t, w = urllib.parse.urlsplit(target), urllib.parse.urlsplit(want)
    return (t.scheme, t.netloc, t.path.rstrip("/")) == (w.scheme, w.netloc, w.path.rstrip("/"))


# A new profile per run: with a reused one, Edge restores the tab of a run that taskkill /F ended,
# and the shot could show that old page instead of URL.
profile = tempfile.mkdtemp(prefix="hc_ui_screenshot_")
p = subprocess.Popen([EDGE, "--headless=new", "--mute-audio", "--autoplay-policy=user-gesture-required",
                      "--disable-gpu", "--no-first-run", f"--remote-debugging-port={a.port}",
                      f"--user-data-dir={profile}", f"--window-size={a.size.replace('x', ',')}", a.url])
try:
    page = None
    for _ in range(40):
        try:
            page = next(x for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{a.port}/json"))
                        if x.get("type") == "page" and same_page(x.get("url", ""), a.url))
            break
        except Exception:
            time.sleep(0.5)
    if not page:
        raise SystemExit("Edge debugging endpoint did not come up")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], suppress_origin=True)
    n = 0

    def cmd(method, **params):
        global n
        n += 1
        ws.send(json.dumps({"id": n, "method": method, "params": params}))
        while True:
            r = json.loads(ws.recv())
            if r.get("method") == "Runtime.exceptionThrown":
                d = r["params"]["exceptionDetails"]
                errors.append(f"exception: {d.get('exception', {}).get('description') or d.get('text')} "
                              f"(line {d.get('lineNumber')})")
            elif r.get("method") == "Runtime.consoleAPICalled" and r["params"]["type"] in ("error", "warning"):
                errors.append("console: " + " ".join(str(x.get("value", x.get("description", "")))
                                                     for x in r["params"]["args"]))
            if r.get("id") == n:
                return r.get("result", {})

    cmd("Runtime.enable")
    cmd("Page.reload")  # reload so errors thrown while the page first ran are reported too
    time.sleep(a.wait)
    if a.tab:
        js = ("(() => { const b = [...document.querySelectorAll('button,[role=tab],a')]"
              f".find(e => e.textContent.trim() === {json.dumps(a.tab)}); if (b) b.click(); return !!b; }})()")
        if not cmd("Runtime.evaluate", expression=js, returnByValue=True)["result"]["value"]:
            print(f"warning: no tab named {a.tab!r}")
        time.sleep(a.wait)
    for js in a.js:
        r = cmd("Runtime.evaluate", expression=js, returnByValue=True)
        if "exceptionDetails" in r:
            errors.append(f"--js failed: {r['exceptionDetails'].get('exception', {}).get('description')}")
        time.sleep(a.js_wait)
    cmd("Runtime.evaluate", expression="1")  # drain pending events
    shot = cmd("Page.captureScreenshot", format="png")
    with open(a.out, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    print("saved", a.out)
    for e in errors:
        print("  JS", e)
finally:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    for _ in range(10):  # Edge's child processes let go of the profile a moment after the kill
        shutil.rmtree(profile, ignore_errors=True)
        if not os.path.exists(profile):
            break
        time.sleep(0.5)
