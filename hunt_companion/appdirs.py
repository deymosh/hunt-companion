"""Where the player's files live: two roots, one for what the player browses and one for the app.

- media (%USERPROFILE%\\Videos\\Hunt Clips): raw\\ (NVIDIA clips, OBS replays, match recordings
  and their marks), shorts\\, music\\, obs_buffer\\ (OBS's recording path, set by obs-setup).
- app (%LOCALAPPDATA%\\HuntCompanion): config.json, data\\ (match archive, records, summaries,
  items, map images), work\\ (render work and the app's caches), logs\\. None of it is meant for
  browsing, and keeping it out of Videos keeps caches out of the player's video library and its
  backups.

`--base DIR` (test instances, tools) keeps one flat root: both parts in DIR. The app passes its
`--base` on to the render child and to a watcher it starts, so they all agree on the paths.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

def videos_dir() -> Path:
    """The Videos known folder. Its folder on disk is "Videos" in every Windows language (Explorer
    only shows a translated name), but the player can move it to another drive or OneDrive, so
    Windows is asked; %USERPROFILE%\\Videos is the fallback."""
    try:
        import ctypes
        import uuid
        guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("18989B1D-99B5-455B-841C-AB7C74E4DDFC").bytes_le)
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            try:
                return Path(out.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(out)
    except (AttributeError, OSError):  # not Windows
        pass
    return Path.home() / "Videos"


MEDIA_ROOT = videos_dir() / "Hunt Clips"
APP_ROOT = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "HuntCompanion"


@dataclass(frozen=True)
class Dirs:
    media: Path
    app: Path
    explicit: bool = False  # from --base: passed on to child processes

    # media root: what the player browses
    @property
    def raw(self) -> Path:
        return self.media / "raw"

    @property
    def shorts(self) -> Path:
        return self.media / "shorts"

    @property
    def music(self) -> Path:
        return self.media / "music"

    # app root: the app's own files
    @property
    def config(self) -> Path:
        return self.app / "config.json"

    @property
    def data(self) -> Path:
        return self.app / "data"

    @property
    def work(self) -> Path:
        return self.app / "work"

    @property
    def app_cache(self) -> Path:
        return self.work / "_app"

    @property
    def log_cache(self) -> Path:
        """The parsed Game.logs (gamelog.all_matches): one file for the app and the watcher, so a new
        parser version reads the old logs once, not once each."""
        return self.app_cache / "matches.json"

    @property
    def logs(self) -> Path:
        return self.app / "logs"

    @property
    def base(self) -> Path | None:
        """The --base these roots came from (None = the defaults); what config.load/save take."""
        return self.media if self.explicit else None

    def base_args(self) -> list[str]:
        """`--base` for a child process: only an explicit root is passed on, so a child started
        without one resolves the same default roots itself."""
        return ["--base", str(self.media)] if self.explicit else []


def resolve(base: Path | None = None, media_root: Path = MEDIA_ROOT, app_root: Path = APP_ROOT) -> Dirs:
    """The roots every process uses: one flat root for an explicit --base, else the two defaults."""
    if base is not None:
        return Dirs(Path(base), Path(base), explicit=True)
    return Dirs(media_root, app_root)
