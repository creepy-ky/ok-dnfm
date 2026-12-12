# ok-dnfm

[中文](README.md) | English

An automation assistant for **Dungeon & Fighter Mobile** (《地下城与勇士：起源》), built on
[ok-script](https://github.com/ok-oldking/ok-script) 3.x. It is a port of the older
[MaaFramework](https://github.com/MaaXYZ/MaaFramework) project `MAA-Dnfm`: screenshots and input
both go through the Androws emulator's ADB (pure ADB mode, no Windows window capture).

## Tasks

| Task | What it does |
| --- | --- |
| Switch - Next Character | Opens the challenge-progress panel, selects the next row and taps Start Game |
| Batch - Character Dailies | Walks the character progress table from top to bottom and finishes whatever dailies are still missing, skipping the ones already marked done |
| Mall - Special Follow | Opens the mall, switches to the Special Follow tab and buys what is available |
| World - Daily Shout | Opens the chat panel, selects the world channel and shouts while the megaphone has charges |
| Mail - Character Mail | Opens the mailbox, claims character mail when it is not empty |
| Mystic Shop - Refresh and Buy | Adventure -> Mystic Shop, spends the free refreshes and buys affordable items |
| Dismantle - Gear | Backpack -> Dismantle, including both confirmations and the reward dialog |

Every task starts in town and returns to town when it finishes. The step-by-step flow of every task
(what it recognises, what it taps, how success is judged) lives in **[docs/task-flows.md](docs/task-flows.md)**.

Which dailies each character runs is now ticked on the **Game -> Character Settings** page (one row per
character with five checkboxes: mall / shout / mail / mystic / dismantle). A tick is saved immediately to
`configs/character_daily.json`, keyed by **character name**, so reordering or renumbering the roster never
shifts the selection. The batch task always runs them in the fixed order mall -> shout -> mail -> mystic ->
dismantle; unchecking all five skips that character; a character that was never configured runs all five.

The batch task is driven by the **character progress table**: it walks the roster from top to bottom and
only runs the items that are not ✓ yet, so an interrupted or unfinished day resumes where it stopped
instead of starting over. When everything is done it returns immediately without clicking anything.
Characters are found by OCR name matching (similarity >= 0.6, exact name as fallback); characters that
cannot be switched to are listed in the result and do not abort the run.

Every task can be stopped at any time: after a stop it clicks nothing further and skips the
"return to town" cleanup. If the display went to sleep (Androws power-save/lock screen) during a
batch run, the task wakes it up (wake key + swipe right to unlock) and continues instead of
failing on a black frame.

## Requirements

- Windows 10/11, Python 3.12
- Androws (Tencent emulator) logged into the game; any 16:9 landscape resolution works (`1360x762` / `1920x1080` tested), the ADB display id is auto-detected
  (cached in `configs/display.json`; set `DNFM_DISPLAY_ID` to pin it)
- adb server port is auto-detected (Androws may change it on every restart); the detected port is
  cached in `configs/adb_port.json`, set `DNFM_ADB_PORT` to pin it. Device serial is usually `emulator-5554`
- if the adb server survives an emulator restart but keeps reporting an empty device list (the previous
  `adb` daemon still owns the port), the app waits 20 s and then restarts that server automatically
- the Display Settings page needs this program to run **as administrator** (Androws is an elevated
  process); the page has a "Restart as administrator" button

## Install

**End users**: download an installer from [Releases](https://github.com/creepy-ky/ok-dnfm/releases):

| File | Size | Notes |
| --- | --- | --- |
| `ok-dnfm-win32-online-setup-<version>.exe` | ~4 MB | Online installer: fetches Python and dependencies on first start, then auto-updates |
| `ok-dnfm-win32-release-setup-<version>.exe` | ~175 MB | Offline installer: Python and dependencies bundled, works without network |
| `ok-dnfm-win32-release-<version>.zip` | ~240 MB | Portable: unpack and run `ok-dnfm.cmd`, no launcher and no auto-update |

After installing, start it from the Start menu / desktop shortcut; the PyAppify launcher checks for
updates on startup.

**Developers**: create the virtual environment in this repository (independent of the installers):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://pypi.org/simple/ --upgrade pip
python -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
```

## Run

**End users** start the installed app from its shortcut; the launcher checks for updates.

**Developers** start it from the venv - **always with the venv interpreter**, because dependencies
live in `.venv`:

```powershell
.\.venv\Scripts\python.exe main.py           # normal start
.\.venv\Scripts\python.exe main_debug.py     # GUI with debug logging

$py = ".\.venv\Scripts\python.exe"
& $py tests\run_task.py mail          # one task from the command line
$env:DNFM_DRY_RUN = "1"               # dry run: never clicks buy / dismantle / claim / send
```

The GUI sidebar has custom pages under Game and Develop:

- **Character Progress**: today's dailies as a dashboard - header (date, Reset all characters, Refresh),
  a big number card ("still N to go" + segmented progress), the per-character list on the left (round
  index, done count, auto-scrolled to the current character) and the selected character's five items on
  the right (reason + status + Reset this character). Data comes from `configs/dnf_state.json` (cleared
  automatically on a new day); "Reset all characters" clears every record after confirmation and the
  detail card can clear just the selected one; "Open Progress File" opens `configs/char_progress.md`;
  the selected character also has "Mark done" to record all five at once (asks first, only touches the
  progress table, reason is stored as "手动标记完成").
- **Character Settings**: five checkboxes per character; a click is saved immediately to
  `configs/character_daily.json` (keyed by nickname). "Bulk by task" picks one daily and "Check all /
  Uncheck all" touches only that one (the other four stay as they are); the header's "Select all /
  Clear all / Refresh" act on every character. Unchecking all five skips that character.
- **Display Settings**: resize the Androws game window to a common 16:9 size (1280x720 / 1366x768 /
  1600x900 / 1920x1080 / 2560x1440; the list only shows sizes that fit both the in-game render
  resolution and the largest canvas measured to fill the window), or "Fit to content" to shrink the window
  to the measured game picture (a minimised or fully covered window tells you to bring it to the front
  first). Only the window size changes, never the in-game render resolution.
  Androws runs as administrator, so this program must too - the page has a "Restart as administrator"
  button (needs `pywin32`, installed with ok-script).
- **Character roster** (Develop): rename, add, delete and reorder the characters - the roster feeds
  everything else (batch scan order, the checkbox rows of Character Settings, the Character Progress
  list). Each row has Move up / Move down / Delete, the card header has Add character / Restore
  built-in defaults, and the page header has Reload / Save. Saving writes `configs/characters.json`
  (indices renumbered 1..N), moves the nickname-keyed selections in `configs/character_daily.json`
  along with any rename and remaps the index-keyed records in `configs/dnf_state.json` by nickname,
  so reordering never shifts today's progress. **Saving reloads the roster immediately**: the other
  pages (Character Progress, Character Settings) are rebuilt on the spot and running tasks match
  nicknames against the latest roster, so no restart is needed.

The UI uses an ok-bd2 styled palette: `src/ui/style/` holds the colour tokens (both light and dark are
overridden), QSS, the MiSans font (`assets/fonts/`, shipped in the repo) and common widgets;
`src/config.py` calls `install_ui_style()` once the Qt application exists, with the ok-bd2 blue
(`#0F6CBD`) pinned as accent.

Custom pages (Character Progress, Character Settings, Display Settings) share one
spacing scale with the library pages, so switching tabs no longer jumps between tight and loose:

- spacing only comes from `src/ui/style/layout.py` and is always a multiple of 4: page gap `PAGE_GAP`
  reuses the library's `PAGE_SPACING` (24), card padding `CARD_MARGINS` (20/16), row padding
  `LIST_ROW_MARGINS` (20/9) and control gaps `GAP_SM` / `GAP_MD`; pages no longer hard-code numbers.
- font sizes only come from the `role` ladder in `src/ui/style/qss.py` (`display` 20/700 page title,
  `subtitle` 15/600 card title, `strong` 13/600, `body` / `secondary` 13/12.5 body, `caption` 12 caption);
  widgets never call `setFont`.
- rows with hairlines (progress details, character settings) follow the library's `SettingRow`: the card
  keeps no horizontal padding and the row supplies 20 px, so dividers span the full width and the
  scrollbar sits on the card edge.

Each task also has a dry-run setting on its task page: when enabled it only recognises and navigates,
and never clicks Buy / Dismantle / Claim / Send.

The log page keeps only task-related lines (framework noise is filtered and long lines are truncated);
set `$env:DNFM_VERBOSE_LOGS = "1"` before starting to see ok-script's full log.

> A bare `python main.py` uses the system interpreter and fails with
> `ModuleNotFoundError: No module named 'ok'`. Either use the full venv path or run
> `.\.venv\Scripts\Activate.ps1` first.

## Character roster

The batch task needs character index and name. Lookup order:
`configs/characters.override.json` -> `configs/characters.json` -> `assets/characters.json`.
Restart the app after editing the roster: the Character Progress and Character Settings pages follow the
new list automatically. Ticks are keyed by **nickname** in `configs/character_daily.json`
(`{"names": {"清浅酒洗涟漪": ["商城", ...]}}`), so reordering or renumbering never shifts them; on first run
the old `NN.name` entries from the task config are migrated once. Renaming a character makes it a new
character (all five on); its old nickname entries stay in the file but are no longer shown.

```json
{
  "characters": [
    {"index": 1, "name": "清浅酒洗涟漪"},
    {"index": 2, "name": "芙若芊芷茹芸"}
  ]
}
```

`configs/` is a runtime directory and is gitignored, so `characters.json` starts from
`assets/characters.json`; copy it to `configs/characters.json` (or use `characters.override.json`)
for your own roster.

| What you want to change | Where |
| --- | --- |
| Which dailies each character runs | Game -> "Character Settings" checkboxes (stored in `configs/character_daily.json`, keyed by nickname) |
| Character roster (name/index) | `configs/characters.override.json` -> `configs/characters.json` -> `assets/characters.json` |

New characters (in the roster but never configured) default to all five on; uncheck them on the Character
Settings page to skip, all five unchecked = skip that character.

Daily completion and the progress table live in `configs/dnf_state.json` and
`configs/char_progress.md` (reset automatically on a new day).

## How it works

- **Pure ADB**: importing `src/config.py` patches ok-script's `DeviceManager` so that the adb client
  talks to the detected adb server with Androws' own `adb.exe`, screenshots use
  `exec-out screencap -p -d <display>`, clicks/swipes/keys/text carry the same display id, and
  ok-script is stopped from killing the adb server. Frames are cached for 0.2 s, so repeated
  `refresh_frame()` calls do not re-capture (a 1080p screencap costs ~0.5 s).
- **Display id auto-discovery**: the game may not live on ADB display 2. `discover_display_id()`
  tries `DNFM_DISPLAY_ID` -> last working id (`configs/display.json`) -> displayIds from
  `dumpsys display` -> common ids (2/3/1/4/0), and accepts one only if `screencap` returns a
  landscape frame at least 1000 px wide. A failed capture rebuilds the adb client and rediscovers.
- **Port auto-discovery**: Androws may pick a different adb port on every restart, so `discover_port()`
  probes `DNFM_ADB_PORT` -> last working port (`configs/adb_port.json`) -> common ports
  (5038/5037/15118/5555) -> every local listening port, confirms each with the adb `host:version`
  handshake and `adb -P <port> devices`, and prefers the server that lists `emulator-5554`.
  A daemon is only started on 5038 when none exists; on a mid-run port change
  `do_screencap()` / `refresh_phones()` rediscover once.
- **Coordinates**: ROIs are relative ratios and templates scale with the frame, so `1360x762` and
  `1920x1080` both work; MAA's `1300x768` coordinates are converted by `box_maa()`.
  `tests/build_templates.py` regenerates `assets/templates/*_1360x762_*.png` from the MAA project.
  `check_resolution()` rejects frames under 960x540, portrait, or more than 6% off 16:9.
- **OCR first**: tabs, buttons, prices and character names are read with OCR; templates only anchor icons.
- **Polling instead of fixed sleeps**: after a tap, `wait_for()` polls for the target screen and
  continues as soon as it appears; a frame is captured at most once per 0.2 s.
- **Log filtering**: `src/dnf/log_noise.py` drops framework noise (FeatureSet, window geometry,
  adb_connect...), keeps only the first and last OCR-init lines, and truncates lines over 320 chars.
  `DNFM_VERBOSE_LOGS=1` disables the filter (and `log_noise._active` keeps later `apply()` calls from
  re-attaching it).
- **The mystic shop is cart-based**: on every refresh the game auto-adds that round's gold items to the
  cart, so the task only settles: if a Buy button is there, buy; otherwise tap the free refresh button.
  Never tap the item cards on the left - that adds more to the cart and buys everything at once.
  Before each refresh it also reads "daily free refreshes x/5" as a fallback: OCR often loses the word
  free ("立即刷新" reads as "立服刷断"), so when the button text looks non-free the remaining count
  decides; running 0 refreshes and 0 buys with no readable counter is recorded as failed/skipped.
- **Robust mall entry**: after a character switch the town top bar may not be drawn yet, so the task
  waits `wait_town_ready(8)`, retries the entry up to 6 rounds (closing sign-in/event pop-ups that cover
  the bar) and falls back to returning to town and re-rendering. Inside the mall it waits for
  `left_menu_ready()` before looking for "特别关注" (swiping early only pushes the list away). The tab
  bar bounces after a swipe, so the click waits for `stable_match()` (same position on two consecutive
  frames) and `is_special_follow()` ("总价格" / "累积积分") confirms the page afterwards; a wrong tab is
  left via the back button and retried, and "Buy" is never clicked on another tab.
- **Power-save / lock screen wake-up**: a sleeping Androws display yields either a nearly black frame
  (mean ~2.6) or a lock page with "省电模式 / 滑动关闭" hints (mean 12-15). `ensure_awake()` checks at
  the start of each step and each loop iteration, sends `KEYCODE_WAKEUP` and swipes right to unlock.
  The dark-frame threshold is 8, not 25, so dark dungeon scenes are not mistaken for a lock screen.
- **Explicit search boxes**: ok-script's `find_one(name)` only searches around the template's own
  position, so every call passes a box built by `DnfBaseTask.box_maa()` / `box_rel()`.
- **The batch task is driven by the progress table**: `pending_targets()` walks the roster in order and
  keeps only items that are not ✓ yet, so an interrupted day resumes where it stopped. Characters are
  located per screen by `scan_for_character()` (up to `min(16, max(3, count // 3 + 2))` sweeps); a
  character that cannot be switched to is noted in the result and the run continues.
- **Window resizing**: `src/dnf/game_window.py` tries **pygetwindow -> two-step SetWindowPos ->
  MoveWindow** on the Androws game window's client area (restoring a maximised/minimised window first);
  whichever brings the client area to the target first (±4 px check) wins, and the result message names
  the strategy. Client area = game picture + 40 px toolbar (`GAME_TOOLBAR_HEIGHT`). The size list is
  limited by the in-game render resolution and the largest canvas measured in `configs/game_window.json`.
  Frames are captured with `PrintWindow(PW_RENDERFULLCONTENT)` (a DWM-composited window returns a black
  bitmap otherwise), falling back to `PW_CLIENTONLY` and then to a screen `BitBlt` (`CAPTUREBLT` is
  `0x40000000`); "Fit to content" skips the toolbar, strips the empty margins (row/column grey std) and
  derives the width from the height at 16:9 so black bars and window borders cannot shrink it step by
  step. Androws runs as administrator, so this program needs to as well (UIPI error 5 ->
  `ELEVATION_HINT`).
- **UI style**: `src/ui/style/` ships an ok-bd2 palette (light and dark tokens), QSS, the MiSans font
  (`assets/fonts/`) and common widgets; `install_ui_style()` runs once the QApplication exists.

## Tests

```powershell
.\run_tests.ps1                     # offline unit tests (tests/Test*.py)

$py = ".\.venv\Scripts\python.exe"
& $py tests\probe_state.py          # capture a frame and print is_town plus template scores
& $py tests\probe_screen.py         # full-screen OCR of the current frame
& $py tests\build_i18n.py           # compile i18n/*/LC_MESSAGES/ok.po into .mo
```

## Limitations

- Only Androws in pure ADB mode; MuMu / LDPlayer / Windows window capture are not supported.
- Resolution is relative now: templates and ROIs scale, so `1360x762` / `1920x1080` and other 16:9
  landscape sizes work; only tiny (< 960x540), portrait or far-from-16:9 frames are rejected.
- Destructive actions (buy, dismantle, claim, send shout) are only verified up to the click in dry-run
  mode; check each task once manually before the first real run.
- The mall "Special Follow" buyable check depends on OCR reading the bottom-left tab and the
  bottom-right Buy button (position and colour).
- Display Settings only changes the Androws window size, not the in-game render resolution; the list of
  sizes is filtered by that resolution, and the program must run as administrator to move the window.
- Colours follow the system light/dark mode (both palettes are overridden with ok-bd2 tokens); the MiSans
  font ships in `assets/fonts/`.

## Packaging and releases

Releases are built by PyAppify: **pushing a `v*` tag produces the installers**, no Rust/MSVC or local
packaging toolchain needed.

```powershell
pwsh scripts\release.ps1 -Note "what changed"   # bump + changelog + commit + tag + push
```

`.github/workflows/build.yml` then runs [ok-oldking/pyappify-action](https://github.com/ok-oldking/pyappify-action)
on `windows-latest` and attaches the output to the matching Release:

| Artifact | Notes |
| --- | --- |
| `ok-dnfm-win32-online-setup-<version>.exe` | Online installer (launcher only, pulls code and deps on first start) |
| `ok-dnfm-win32-release-setup-<version>.exe` | Offline installer (Python and deps bundled) |
| `ok-dnfm-win32-release-<version>.zip` | Portable archive (run `ok-dnfm.cmd`) |

Settings live in `pyappify.yml`: `git_url` points at this repository (the launcher clones from it and
auto-updates), `keep_releases: 5` keeps the newest five release tags. Update notes come from
`CHANGELOG.md` (`## <tag>` starts a version, `- ` starts a note).

> Local packaging also works with the official prebuilt launcher: put the `pyappify.exe` from
> [Releases](https://github.com/ok-oldking/pyappify/releases) next to `pyappify.yml` and run it; it clones
> the code, downloads Python, installs dependencies and creates `data/`. Ship
> `pyappify.exe + pyappify.yml + data/` as the offline package.

## License / credits

- [ok-script](https://github.com/ok-oldking/ok-script)
- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — templates and flow logic of the original `MAA-Dnfm`
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)

Projects using ok-script must credit [ok-script.com](https://ok-script.com) or the
[GitHub repository](https://github.com/ok-oldking/ok-script).
