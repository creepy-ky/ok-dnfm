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
| Batch - Character Dailies | Finds characters whose mystic shop can be refreshed, switches to each and runs the selected dailies |
| Mall - Special Follow | Opens the mall, switches to the Special Follow tab and buys what is available |
| World - Daily Shout | Opens the chat panel, selects the world channel and shouts while the megaphone has charges |
| Mail - Character Mail | Opens the mailbox, claims character mail when it is not empty |
| Mystic Shop - Refresh and Buy | Adventure -> Mystic Shop, spends the free refreshes and buys affordable items |
| Dismantle - Gear | Backpack -> Dismantle, including both confirmations and the reward dialog |

Every task starts in town and returns to town when it finishes. The step-by-step flow of every task
(what it recognises, what it taps, how success is judged) lives in **[docs/task-flows.md](docs/task-flows.md)**.
In the batch task each character has its own selection: the task page lists one row per character
(`01.清浅酒洗涟漪`, ...) with five checkboxes (mall / shout / mail / mystic / dismantle), processed in
that fixed order. Unchecking all five skips that character; a character without its own row yet runs
all five by default.

The batch task has no cap on how many characters it handles: it keeps going while any character
still shows a refreshable Mystic Shop. Press the stop button (or `F9`) to interrupt it.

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

## Install

Easiest: double-click `安装.cmd` (creates `.venv`, upgrades pip, installs requirements, self-checks).

Manual equivalent:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://pypi.org/simple/ --upgrade pip
python -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
```

## Run

Easiest: double-click `启动.cmd` (no console) or `启动-调试.cmd` (keeps the console with logs).

Or start it manually - **always with the venv interpreter**, because dependencies live in `.venv`:

```powershell
.\.venv\Scripts\python.exe main.py           # normal start
.\.venv\Scripts\python.exe main_debug.py     # GUI with debug logging

$py = ".\.venv\Scripts\python.exe"
& $py tests\run_task.py mail          # one task from the command line
$env:DNFM_DRY_RUN = "1"               # dry run: never clicks buy / dismantle / claim / send
```

The GUI sidebar has a read-only "Character Progress" page under Game: one row per character with
today's five dailies (✓ done / ✗ failed or skipped / — not run yet, the current character is marked
with ▶). Refresh re-reads `configs/dnf_state.json`; Open Progress File opens `configs/char_progress.md`.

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
Restart the app after editing the roster: per-character checkbox rows are rebuilt from it on startup,
and rows whose index no longer exists are removed. New characters default to all five dailies on.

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
| Which dailies each character runs | "Batch - Character Dailies" config page checkboxes (stored in `configs/DnfBatchDailyTask.json`) |
| Character roster (name/index) | `configs/characters.override.json` -> `configs/characters.json` -> `assets/characters.json` |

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
  `DNFM_VERBOSE_LOGS=1` disables the filter.
- **The mystic shop is cart-based**: on every refresh the game auto-adds that round's gold items to the
  cart, so the task only settles: if a Buy button is there, buy; otherwise tap the free refresh button.
  Never tap the item cards on the left - that adds more to the cart and buys everything at once.
- **Power-save / lock screen wake-up**: a sleeping Androws display yields either a nearly black frame
  (mean ~2.6) or a lock page with "省电模式 / 滑动关闭" hints (mean 12-15). `ensure_awake()` checks at
  the start of each step and each loop iteration, sends `KEYCODE_WAKEUP` and swipes right to unlock.
  The dark-frame threshold is 8, not 25, so dark dungeon scenes are not mistaken for a lock screen.
- **Explicit search boxes**: ok-script's `find_one(name)` only searches around the template's own
  position, so every call passes a box built by `DnfBaseTask.box_maa()` / `box_rel()`.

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

## Packaging (portable build)

A ready-made build lives at `dist/ok-dnfm-win32-portable.zip` (about 250 MB); unzip it and run
`ok-dnfm.exe`. See the Chinese README for the full build steps
(`pyinstaller main.spec`, then copy `assets/`, `i18n/` and `configs/`).

## License / credits

- [ok-script](https://github.com/ok-oldking/ok-script)
- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — templates and flow logic of the original `MAA-Dnfm`
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)

Projects using ok-script must credit [ok-script.com](https://ok-script.com) or the
[GitHub repository](https://github.com/ok-oldking/ok-script).
