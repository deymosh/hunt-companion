"""python -m hunt_companion <command> [options]

  app        the desktop app (--tray, --browser, --port, --base)
  watcher    background capture: OBS replay buffer, NVIDIA clips, match recordings
  clip       one fight as a video under 10 MB, for a chat (--group ID --out FILE)
  matches    list the matches found in Game.log and the archive
  obs-setup  configure OBS (HuntCompanion profile, websocket, test save)
  overlay    the status overlay (started by the watcher; --demo shows sample messages)

`python -m hunt_companion <command> --help` shows a command's options.
`python -m hunt_companion --version` (`-V`) prints the version and exits.
"""
from __future__ import annotations

import importlib
import sys

from hunt_companion import __version__

COMMANDS = {
    "app": "hunt_companion.app.server",
    "watcher": "hunt_companion.capture.watcher",
    "clip": "hunt_companion.fights.export",
    "matches": "hunt_companion.gamelog",
    "obs-setup": "hunt_companion.capture.obs_setup",
    "overlay": "hunt_companion.overlay",
}


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in ("-V", "--version"):
        print(f"Hunt Companion {__version__}")
        raise SystemExit(0)
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__.strip())
        raise SystemExit(0 if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help") else 2)
    name = sys.argv.pop(1)
    sys.argv[0] = f"hunt_companion {name}"
    importlib.import_module(COMMANDS[name]).main()


if __name__ == "__main__":
    main()
