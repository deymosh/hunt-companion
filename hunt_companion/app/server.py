"""The desktop app: a local HTTP server for ui/ plus a small JSON API, shown in a native window.

The server listens on 127.0.0.1 (random port) and the UI is shown with Edge WebView2 via
pywebview. The capture watcher is a separate background process, so capture keeps working with the
app closed; the app only shows and controls it. A tray icon shows whether the watcher runs, and a
toast says when a new Short is ready.

  "venv\\Scripts\\Hunt Companion.exe"                              # normal (desktop shortcut, Ctrl+Alt+H)
  "venv\\Scripts\\Hunt Companion.exe" -m hunt_companion app --tray  # only the tray icon (at sign-in)
  venv\\Scripts\\python.exe  -m hunt_companion app --browser  # open in the default browser instead
Errors go to %LOCALAPPDATA%\\HuntCompanion\\logs\\app.log (appdirs).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import logging.handlers
import mimetypes
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from hunt_companion import appdirs, config

from hunt_companion.paths import ICON, UI
from hunt_companion.app.winshell import center_window, register_aumid, set_window_chrome
from hunt_companion.app.api import App, setup_logging

log = logging.getLogger("app")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Connections that may wait to be accepted. A page asks for about 25 files at once, and with the
    # default (5) Windows refused 33 of 320 requests while the app was busy, which left a page broken.
    request_queue_size = 128

    def handle_error(self, request, client_address):
        """A browser hanging up mid-request (a closed window, a seek in a video) is normal and logs
        nothing. Anything else goes to app.log: the default prints to a console pythonw doesn't have."""
        if not isinstance(sys.exception(), ConnectionError):
            log.exception("request failed")


mimetypes.add_type("video/mp4", ".mp4")

mimetypes.add_type("audio/mp4", ".m4a")

mimetypes.add_type("text/javascript", ".js")

mimetypes.add_type("video/x-matroska", ".mkv")  # WebView2 plays OBS's H.264/AAC mkv directly (tested)

class Handler(BaseHTTPRequestHandler):
    app: App
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # quiet
        pass

    def send_json(self, code: int, obj) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, p: Path, cache: bool = False) -> None:
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip()) if rng else None
        if m and (m[1] or m[2]):
            if m[1]:
                start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
            else:  # suffix range: last N bytes
                start = max(0, size - int(m[2]))
            if start > end or start >= size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(HTTPStatus.OK)
        length = end - start + 1
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(start)
            left = length
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass  # the player seeked / closed the stream

    def foreign(self) -> bool:
        """Reject DNS-rebinding (Host) and cross-site POSTs (Origin) from other web pages."""
        port = self.server.server_address[1]
        ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in ok or (origin and origin.split("//")[-1] not in ok):
            self.send_json(403, {"error": "forbidden"})
            return True
        return False

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if self.foreign():
            return
        try:
            a = self.app
            routes = {"/api/status": a.status, "/api/groups": a.groups, "/api/matches": a.match_stats,
                      "/api/config": lambda: {"config": a.settings(), "defaults": config.DEFAULTS,
                                              "choices": {f"{s}.{k}": v for (s, k), v in config.CHOICES.items()}},
                      "/api/disk": lambda: a.disk.value or a._disk(), "/api/music": a.music_list,
                      "/api/recordings": a.recording_list, "/api/items": a.items, "/api/loadouts": a.loadouts,
                      "/api/update": a.update_info, "/api/maps": a.maps_info}
            if path in routes:
                return self.send_json(200, routes[path]())
            if path == "/api/map":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                res = a.map_detail((qs.get("id") or [""])[0])
                return self.send_json(404 if "error" in res else 200, res)
            if path == "/api/recording":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                res = a.recording_detail((qs.get("id") or [""])[0])
                return self.send_json(404 if "error" in res else 200, res)
            if path == "/api/obs-level":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                res = a.obs_level((qs.get("stem") or [""])[0])
                return self.send_json(404 if "error" in res else 200, res)
            if path.startswith("/media/"):
                kind, _, rest = path[len("/media/"):].partition("/")
                p = a.media(kind, rest)
                return self.send_file(p, cache=kind in ("thumb", "obs", "poster", "shortposter", "map")) if p \
                    else self.send_json(404, {"error": "not found"})
            rel = "index.html" if path in ("/", "") else urllib.parse.unquote(path.lstrip("/"))
            p = (UI / rel).resolve()
            if UI.resolve() in p.parents and p.is_file():
                return self.send_file(p)
            self.send_json(404, {"error": "not found"})
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass
        except Exception as e:
            log.exception("GET %s", path)
            self.send_json(500, {"error": str(e)})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if self.foreign():
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            a = self.app
            if path == "/api/render":
                d = a.cfg["shorts"]
                code, res = a.render(str(body.get("group", "")), str(body.get("layout", d["layout"])),
                                     float(body.get("music_vol", d["music_vol"])), str(body.get("audio", "auto")),
                                     str(body["recording"]) if body.get("recording") else None)
                return self.send_json(code, res)
            simple = {
                "/api/marks": lambda: a.save_marks(str(body.get("recording", "")), body.get("marks")),
                "/api/watcher": lambda: a.watcher(str(body.get("action", ""))),
                "/api/open": lambda: a.open(str(body.get("kind", "")), body.get("name")),
                "/api/favorite": lambda: a.set_favorite(str(body.get("group", "")), bool(body.get("on"))),
                "/api/delete": lambda: a.delete(str(body.get("group", "")), str(body.get("what", ""))),
                "/api/clean": lambda: a.clean(str(body.get("what", ""))),
                "/api/music/pack": a.music_pack,
                "/api/maps/download": a.maps_download,
                "/api/update/check": lambda: a.update_info(force=True),
                "/api/update/install": a.update_install,
                "/api/map-point": lambda: a.map_point(body),
                "/api/link": lambda: a.open_link(str(body.get("key", ""))),
                "/api/loadout": lambda: (a.records.delete_loadout(str(body.get("delete"))) if body.get("delete")
                                         else a.records.put_loadout(body.get("loadout") or {}, a.known_items())),
                "/api/night-loadout": lambda: a.records.set_night(str(body.get("night", "")), body.get("loadout")),
                "/api/fight-weapon": lambda: a.records.set_fight(str(body.get("group", "")), body.get("weapon"),
                                                                 a.known_items()),
                "/api/config": lambda: a.save_config(body.get("config") or {}),
                "/api/focus": lambda: (a.focus(body.get("group")), {"ok": True})[1],
                "/api/quit": lambda: (threading.Timer(0.3, a.quit, kwargs={"stop_watcher": bool(body.get("stop_watcher"))}).start(),
                                      {"ok": True})[1],
            }
            if path in simple:
                res = simple[path]()
                return self.send_json(400 if "error" in res else 200, res)
            self.send_json(404, {"error": "not found"})
        except Exception as e:
            log.exception("POST %s", path)
            self.send_json(500, {"error": str(e)})

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, help="one folder holding everything (test instances); default: "
                                              "Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion")
    ap.add_argument("--browser", action="store_true", help="open in the default browser instead of a window")
    ap.add_argument("--tray", action="store_true", help="only the tray icon, and the watcher (used at sign-in)")
    ap.add_argument("--port", type=int, default=0, help="0 = any free port")
    ap.add_argument("--no-window", action="store_true", help=argparse.SUPPRESS)  # server only (testing)
    a = ap.parse_args()
    dirs = appdirs.resolve(a.base)
    setup_logging(dirs.logs)

    port_file = dirs.app_cache / "app.port"
    port_file.parent.mkdir(parents=True, exist_ok=True)
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\hunt-companion-app")
    if ctypes.windll.kernel32.GetLastError() == 183 and port_file.exists():  # already open: bring it up
        if a.tray:
            return
        try:
            port = int(port_file.read_text())
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/focus", b"{}",
                                                          method="POST"), timeout=2)
            return
        except Exception:
            pass  # stale port file: start normally

    register_aumid()  # before any window exists, so the taskbar groups us as Hunt Companion
    app = App(dirs)
    Handler.app = app
    srv = Server(("127.0.0.1", a.port), Handler)
    app.url = url = f"http://127.0.0.1:{srv.server_address[1]}/"
    port_file.write_text(str(srv.server_address[1]))
    threading.Thread(target=srv.serve_forever, daemon=True, name="http").start()
    log.info("started at %s (pid %d, %s)", url, os.getpid(), Path(sys.executable).name)
    if sys.stdout:
        print(f"Hunt Companion at {url}", flush=True)

    if a.no_window:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    from hunt_companion.app import tray
    app.tray = tray.Tray(str(ICON), "Hunt Companion", app.tray_menu, lambda: app.focus(),
                            on_balloon=lambda gid: app.focus(gid)).start()
    threading.Thread(target=app.background, daemon=True, name="background").start()
    if a.tray and not app.watcher_running():
        app.watcher("start")

    if not a.browser:
        from importlib.util import find_spec
        if find_spec("webview"):
            if a.tray:  # only the tray icon until it is opened: no WebView2 while Hunt is played
                opened, page = threading.Event(), {"url": url}

                def first_open(group=None):
                    if group:
                        page["url"] = f"{url}#group={urllib.parse.quote(group)}"
                    opened.set()

                app.opener = first_open
                opened.wait()  # Quit in the tray ends the process from here (App.quit)
                url = page["url"]
            import webview
            win = webview.create_window("Hunt Companion", url, width=1440, height=900, min_size=(1100, 700),
                                        background_color="#0f0d0b")
            app.window = win

            def before_show():  # runs on the GUI thread just before the first Show()
                try:
                    center_window(int(win.native.Handle.ToInt64()))
                except Exception:
                    log.exception("center window")

            def on_shown():
                try:
                    app.hwnd = int(win.native.Handle.ToInt64())
                    set_window_chrome(app.hwnd)
                except Exception:
                    log.exception("window chrome")

            def on_closing():
                if app.quitting or not app.cfg["app"]["close_to_tray"]:
                    return True
                threading.Thread(target=win.hide, daemon=True).start()  # keep running in the tray
                return False

            win.events.before_show += before_show
            win.events.shown += on_shown
            win.events.closing += on_closing
            webview.start(icon=str(ICON))
            app.quitting = True
            if app.tray:
                app.tray.stop()
            return
    import webbrowser
    if not a.tray:
        webbrowser.open(url)
    try:
        while not app.quitting:
            time.sleep(1)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
