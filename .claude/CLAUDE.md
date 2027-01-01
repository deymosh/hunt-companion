# Hunt Companion

A local Windows companion app for Hunt: Showdown 1896. The companion is the main job: its
own match archive and stats, fights captured with separate game/Discord/mic tracks, and
loadouts with their cost. Sharing is one button: Copy clip puts a small video of a fight on the
clipboard. Everything runs on the player's PC with free tools, costs the game no frames that
weren't measured, and keeps teammates' voices (Discord, mic) out of copied clips when OBS
recorded the fight (without OBS, the NVIDIA mix stays). English is the main language of the app,
the code and the docs; Spanish is the second one the game readers must support.

Read before changing anything: `README.md` and `docs/guide.md` (what the user sees), `docs/internals.md`
(how it works and the measurements behind each threshold), `docs/roadmap.md` (planned work).

## Layout

One package, `hunt_companion/`, run from the checkout with `python -m hunt_companion <command>`
(commands: `app`, `watcher`, `clip`, `matches`, `obs-setup`; dispatch in `__main__.py`).

- `maps.py` (map layer: maps, categories, shared points in `data/map_points.json`, the
  player's points), `config.py` (settings, `config.json`), `gamelog.py` (Game.log parser + archive), `ffmpeg.py`
  (tool lookup, `NOWIN`, `run`), `processes.py` (running programs, low priority), `steam.py` (playtime), `paths.py` (checkout paths, `command()` for child processes),
  `updates.py` (latest GitHub release, changelog sections; `__version__` is in `__init__.py`).
- `fights/`: `clips` (names, recordings, marks, grouping) -> `align` (audio offsets, OBS track 1) ->
  `merge` (one video per fight) -> `cuts` (death screens, black tail, kept segments) -> `export`
  (the small copy for a chat, the `clip` command). `fights/__init__.py` exports what the app,
  watcher and tools use (`hs.X`).
- `capture/`: `watcher` (background capture), `obs` (launch OBS, encoder
  sync), `obs_ws` (obs-websocket v5 client, stdlib), `obs_setup`, `recordings` (manual mode).
- `app/`: `server` (HTTP handler, window, `main`), `api` (the `App` class behind the API),
  `records` (favourites, deleted, loadouts), `startup` (start with Windows), `winshell` (Win32 helpers), `tray`.
- `ui/`: vanilla JS, no build step. `index.html`; `js/` loads as plain scripts sharing one
  global scope (`core` first, one file per tab, `events`, then `main` runs `init()`); `css/`
  files load in number order, which is the cascade: never move a rule to an earlier file.
- `tools/`: `hunt_items.py` (item list from the wiki), `map_images.py` (blank maps from the
  wiki, Crytek's art: user's PC only),
  `ui_screenshot.py` / `screen_shot.py`
  (screenshots), `make_icon.py`.
- `scripts/`: `setup.ps1` (installs everything, creates the shortcuts), `update.ps1` (installs a
  release: refuses a git checkout on a branch or with changes), `start_watcher.bat`,
  `stop_watcher.bat`, `stop_app.ps1` (used by the installer). `installer/`: `build.ps1` (the portable zip and the
  Inno Setup installer, from one staged folder in `dist/`), `smoke_test.ps1` (CI only). `tests/`: pytest, pure logic only. CI: `.github/workflows/ci.yml`.
- User data never lives in the repo. `appdirs.py` resolves two roots, and no other file builds
  them: media `Videos\Hunt Clips` (`raw`, `obs_buffer`; Videos from the
  known folder) and app `%LOCALAPPDATA%\HuntCompanion` (`config.json`, `data`, `work`, `logs`).
  `--base DIR` puts both in one folder and is passed on to
  child processes (`Dirs.base_args`).

## Commands

- Setup: `.\scripts\setup.ps1` (idempotent; `-NoObs`, `-NoStartup`, `-NoItems`, `-NoMaps`).
- Checks: `venv\Scripts\python.exe -m pytest -q` and `venv\Scripts\python.exe -m ruff check --select F hunt_companion tools tests`.
- App: `"venv\Scripts\Hunt Companion.exe" -m hunt_companion app` (`--browser`, `--tray`, `--port`, `--base`).
  The exe is Python under our own name (`launcher/`, built by `scripts\build_launcher.ps1`).
  A second instance with the same `--base` only focuses the running one (mutex); test
  instances use `--base` on a temp folder and their own `--port`.
- Small clip of a fight: `venv\Scripts\python.exe -m hunt_companion clip --group ID --out FILE.mp4`.
- Package: `.\installer\build.ps1` (`-StageOnly` needs no Inno Setup). Running from the source, the installer and the
  portable zip are all supported; `paths.kind()` says which one this is.
- Child processes run `python -m hunt_companion ...` with `cwd` = the checkout (`paths.ROOT`).
  The watcher is found by its command line (`-m hunt_companion watcher`) and by its mutex.
- After changing Python code, restart the watcher (`scripts\stop_watcher.bat`, then
  `scripts\start_watcher.bat`) and the app; UI files are re-read on reload.
- Screenshots: `tools\ui_screenshot.py` (headless Edge, muted, `--js` steps, prints JS errors);
  `tools\screen_shot.py` for native chrome, tray and toasts. Before/after shots go to
  `%LOCALAPPDATA%\HuntCompanion\work\_ui_review\<topic>\{before,after}`.
- Python is the venv's 3.12, installed by setup.

## Code conventions

- Comments and docs state current behaviour and the reason for it. No "used to", "now",
  "the fix" or session dates; history lives in git. Thresholds cite the measurement
  behind them (see `docs/internals.md`).
- Docs say what, how and why in terms of the product. Never who decided it, what the maintainer or a
  player prefers, or whose PC it was: give the technical reason. Measurements keep the sample size
  and the result, without play times, hours of the day, region, squad habits, dates or hardware models.
- Every child process of the watcher gets `CREATE_NO_WINDOW` (`hs.NOWIN`). The watcher
  runs without a console, and each console child would flash a window.
- Settings go through `config` (DEFAULTS, validation, atomic save). CLI flags win over
  `config.json`, and the watcher reloads it on mtime change.
- JSON state files are written atomically (tmp + `os.replace`).
- Cache formats carry a version (`gamelog.CACHE_VERSION`).
  Bump it when the parser learns something, so old caches are recomputed.
- Clips are identified by parsing the full name with `fights.clips.NAME_RE`, never with filename globs.
- New pure logic gets a test in `tests/`. Fixtures are synthetic: real Game.log lines
  contain other players' names.

## UI conventions

- **Do all UI work in the main session** (load the frontend-design skill first) and show
  before/after screenshots. Never delegate UI or design work.
- Look: dark background, bone text, oxblood and brass. Georgia for display, Bahnschrift
  (`--data`) for numbers and labels, Segoe UI for body text. Kills are oxblood tally marks.
  The native title bar already says "Hunt Companion", so the top bar doesn't repeat it.
- Sibling panels in a row stretch to one height (`.settings-grid`, `.stats-grid`
  `align-items: stretch`; the last panel of a `.settings-col` takes `flex: 1`).
- Header icon buttons are 30 px squares with SVG icons, never text glyphs.
- The clip player is 16:9 and never stretches or gets bars: its width follows the height left under
  the header. In Tracks the mixer sits beside it from 1200 px.
- Keys: C X S P O , for the tabs, L for the log drawer, Ctrl+C to copy the fight, ? for help.
- DOM listeners receive the Event as their first argument: wrap a function with an
  optional flag (`onSeek` -> `syncAudios(true)`) instead of passing it directly.

## Hard constraints

- **Never read or write game memory, inject into the game or touch Easy Anti-Cheat.** The
  only game inputs are `Game.log`, NVIDIA's clips and OBS captures.
- **Never store other players' names or IDs** from logs or screenshots.
- **Public repo: nothing personal reaches the tree or a commit.** No user names, profile
  paths, machine names, IPs, emails or tokens in code, docs, fixtures or messages. Write
  `%USERPROFILE%` or `C:\Users\you`. No game assets, clips or scraped data in the repo.
- **Browser and media tests are muted:** headless Edge/Chromium always gets
  `--mute-audio --autoplay-policy=user-gesture-required`. Never generate test tones on
  the speakers. Kill stray headless Edge processes afterwards.
- **Leave the player's own OBS profiles alone.** Setup only writes
  the HuntCompanion profile and scene collection. OBS stays force-closed only when no
  output is active.
- **Setup is automatic:** missing software and config are installed and configured by
  idempotent scripts (`scripts\setup.ps1`, `obs-setup`), never left as a manual checklist.
  The manual steps stay in the README as documentation.
- Deletes go to the Recycle Bin (SHFileOperationW). Deleted clip names are recorded so
  the watcher's backfill doesn't copy them back.
  The one exception is `watcher.remove_nvidia_original` (off by default): NVIDIA's duplicate
  is deleted permanently, and only once `raw\` holds a file of the same size.
- Third-party data needs a clear licence. The wiki item data (CC BY-SA) is stored with
  source and licence. Fan-site data without a licence (e.g. huntshowdownravenhq.com map
  positions) is linked to, never scraped, unless the owner agrees. Judge a download by
  its content, not its HTTP status: some dead endpoints answer with an HTML 404 page.

## Pitfalls

- **Clip number vs timestamp:** a glob like `*.37.*` also matches `22.37.54.45`. Once
  this made ffmpeg overwrite two backup clips.
- Paths contain spaces and a double space (`Hunt  Showdown`). Quote them, and use
  `-LiteralPath` in PowerShell.
- OBS audio tracks are not sample-aligned with each other (~10 ms), so never sum them.
  Align track 1 alone.
- With ffmpeg `-copyts`, an output `-t` counts from 0 and cuts everything. Use an input `-to`.
- `drawtext` font paths need forward slashes and an escaped colon. Otherwise ffmpeg falls
  back to fontconfig and fails.
- Explorer "reveal" needs a long-lived STA thread (`_shell_worker`). A short-lived thread
  that calls CoUninitialize silently never opens Explorer, and `explorer /select,` with a
  list argument breaks on spaces.
- The NVIDIA app's MCP server allows only a few sessions, never frees abandoned ones (HTTP
  503) and is rate limited. Reuse one session per process and DELETE it at exit.
- OBS ignores WM_CLOSE when minimized to the tray. OBS also reads its profile only at
  start and overwrites it on exit, so write profile files only while it is closed.

## Git

- **Branch + PR, never direct commits to `master`.** Branch `<type>/<short-kebab-slug>`
  (Conventional Commits types), one branch per request, then `gh pr create` with a real
  summary. Merging is a separate, explicit step.
- Conventional Commits with a scope when useful (`feat(stats):`, `fix(ui):`, `docs:`).
  One logical change per commit; stage specific files. A multi-part request is done one
  task at a time: implement, verify, commit, then the next.
- **No push, PR, tag or other remote operation without an explicit go-ahead.**
- A release: bump `__version__`, move `CHANGELOG.md`'s Unreleased items under `## [X.Y.Z] - date`,
  merge, then push the `vX.Y.Z` tag; `.github/workflows/release.yml` publishes it. User-facing changes add a line under Unreleased.
- Every agent commit ends with one `Co-Authored-By:` trailer per model that wrote part of
  the change, whatever the tool or provider. Name the model, never just the tool ("Claude
  Code"). Add an email only when the vendor documents one for this purpose
  (`Claude Opus 5.5 <noreply@anthropic.com>`); otherwise give the name alone
  (`Co-Authored-By: DeepSeek V4.1 Flash`), never a guessed address. When a subagent wrote
  code that the main session reviewed and committed, both models get a trailer.
- English only in code, comments, commits and PRs. No literal `@word` in messages or
  comments (GitHub mentions). Messages stand on their own: the behaviour changed and how
  it was verified, never local paths or the state of this machine.
- Sub-agents may do non-UI work, but the main session reviews every diff and runs the
  checks itself before committing.
