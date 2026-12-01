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

Every task starts in town and returns to town when it finishes. In the batch task each character
has its own selection: the task page lists one row per character (`01.清浅酒洗涟漪`, ...) with five
checkboxes (mall / shout / mail / mystic / dismantle). Unchecking all five skips that character;
a character without its own row falls back to the global `Daily Tasks` option.

## Requirements

- Windows 10/11, Python 3.12
- Androws (Tencent emulator) logged into the game with the default resolution (ADB display 2 -> `1360x762`)
- Androws ADB server port `5038`, device serial `emulator-5554` (see `src/dnf/androws.py`)

## Install

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://pypi.org/simple/ --upgrade pip
python -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
```

## Run

```powershell
python main_debug.py                   # GUI with debug logging
python tests/run_task.py mail          # one task from the command line
$env:DNFM_DRY_RUN = "1"                # dry run: never clicks buy / dismantle / claim / send
```

## Character roster

The batch task needs character index and name. Lookup order:
`configs/characters.override.json` -> `configs/characters.json` -> `assets/characters.json`.
Restart the app after editing the roster: per-character checkbox rows are rebuilt from it on startup,
and rows whose index no longer exists are removed.

## How it works

- **Pure ADB**: importing `src/config.py` patches ok-script's `DeviceManager` so that the adb client
  talks to `127.0.0.1:5038` with Androws' own `adb.exe`, screenshots use
  `exec-out screencap -p -d 2`, and clicks/swipes/keys/text all pass `-d 2`.
- **Coordinates**: MAA templates and ROIs used a `1300x768` frame (including the 40px Androws toolbar),
  which is mapped to the `1360x762` ADB frame with `x/1300*1360` and `(y-40)/728*762`.
  `tests/build_templates.py` regenerates `assets/templates/*_1360x762_*.png` from the MAA project.
- **OCR first**: tabs, buttons, prices and character names are read with OCR; templates only anchor icons.
- **Explicit search boxes**: ok-script's `find_one(name)` only searches around the template's own
  position, so every call passes a box built by `DnfBaseTask.box_maa()` / `box_rel()`.

## Tests

```powershell
.\run_tests.ps1                     # offline unit tests (tests/Test*.py)
python tests/probe_state.py         # capture a frame and print is_town plus template scores
python tests/probe_screen.py        # full-screen OCR of the current frame
python tests/build_i18n.py          # compile i18n/*/LC_MESSAGES/ok.po into .mo
```

## License / credits

- [ok-script](https://github.com/ok-oldking/ok-script)
- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — templates and flow logic of the original `MAA-Dnfm`
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)

Projects using ok-script must credit [ok-script.com](https://ok-script.com) or the
[GitHub repository](https://github.com/ok-oldking/ok-script).
