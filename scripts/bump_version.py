#!/usr/bin/env python3
"""升级项目版本号并把本次更改说明写入 CHANGELOG。

版本号以 ``pyproject.toml`` 里 ``[project].version`` 为准，同步写入
``src/config.py`` 的 ``version``（GUI 关于页显示用），并在 ``CHANGELOG.md``
的 ``## [Unreleased]`` 下面插入一条带日期的新版本记录。

用法::

    python scripts/bump_version.py --note "修复XXX；新增YYY"          # 1.0.0 -> 1.0.1
    python scripts/bump_version.py --part minor --note "..."          # 1.0.0 -> 1.1.0
    python scripts/bump_version.py --part major --note "..."          # 1.0.0 -> 2.0.0
    python scripts/bump_version.py --set 1.2.3 --note "..."           # 指定版本
    python scripts/bump_version.py --dry-run --note "..."             # 只看结果不落盘

``--note`` 的每个非空行会变成 CHANGELOG 里的一条列表项，行内也可以用
``；`` 或 ``;`` 分隔多条。
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
CONFIG_PY = ROOT / "src" / "config.py"
CHANGELOG = ROOT / "CHANGELOG.md"

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def read_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not match:
        raise SystemExit("pyproject.toml 里找不到 [project].version")
    return match.group(1)


def bump(current: str, part: str) -> str:
    match = SEMVER_RE.match(current)
    if not match:
        raise SystemExit(f"当前版本号 {current!r} 不是 MAJOR.MINOR.PATCH 格式")
    major, minor, patch = (int(group) for group in match.groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def note_items(note: str) -> list[str]:
    items: list[str] = []
    for line in note.splitlines():
        for piece in re.split(r"[；;]", line):
            piece = piece.strip().lstrip("-*").strip()
            if piece:
                items.append(piece)
    return items


def update_pyproject(new: str) -> None:
    text = PYPROJECT.read_text(encoding="utf-8")
    text, count = re.subn(
        r'^(version\s*=\s*")[^"]+(")',
        lambda m: f"{m.group(1)}{new}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise SystemExit("pyproject.toml 写入版本号失败")
    PYPROJECT.write_text(text, encoding="utf-8", newline="\n")


def update_config(new: str) -> None:
    if not CONFIG_PY.exists():
        return
    text = CONFIG_PY.read_text(encoding="utf-8")
    text, count = re.subn(
        r'^(version\s*=\s*")[^"]+(")',
        lambda m: f"{m.group(1)}{new}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise SystemExit("src/config.py 写入版本号失败")
    CONFIG_PY.write_text(text, encoding="utf-8", newline="\n")


HEADER = """# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，记录格式参考
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

"""


def update_changelog(new: str, items: list[str]) -> None:
    text = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else HEADER
    if not text.endswith("\n"):
        text += "\n"

    if not re.search(r"^## \[Unreleased\]", text, flags=re.MULTILINE):
        # 没有 Unreleased 段时，插在文件开头的说明之后（第一个 ## 之前）。
        match = re.search(r"^## ", text, flags=re.MULTILINE)
        insert_at = match.start() if match else len(text)
        text = text[:insert_at] + "## [Unreleased]\n\n" + text[insert_at:]

    today = datetime.now().strftime("%Y-%m-%d")
    bullets = "\n".join(f"- {item}" for item in items) if items else "- 无详细说明"
    block = f"## [{new}] - {today}\n\n### 变更\n\n{bullets}\n\n"

    # 插到 [Unreleased] 段末尾（下一个 "## [" 之前）。
    unreleased = re.search(r"^## \[Unreleased\]", text, flags=re.MULTILINE)
    assert unreleased is not None
    following = re.search(r"^## \[", text[unreleased.end():], flags=re.MULTILINE)
    insert_at = unreleased.end() + following.start() if following else len(text)
    if insert_at == len(text) and not text.endswith("\n\n"):
        text = text.rstrip("\n") + "\n\n"

    if f"## [{new}]" in text:
        raise SystemExit(f"CHANGELOG.md 里已经存在版本 {new} 的记录")

    text = text[:insert_at] + block + text[insert_at:]
    CHANGELOG.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="升级版本号并写 CHANGELOG")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--part", choices=("major", "minor", "patch"), default="patch",
                       help="按语义化版本升级哪一位，默认 patch")
    group.add_argument("--set", dest="explicit", help="直接指定新版本号，如 1.2.3")
    parser.add_argument("--note", default="", help="本次更改说明，多行或分号分隔多条")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不修改文件")
    args = parser.parse_args()

    current = read_version()
    new = args.explicit if args.explicit else bump(current, args.part)
    if not SEMVER_RE.match(new):
        raise SystemExit(f"目标版本号 {new!r} 不是 MAJOR.MINOR.PATCH 格式")
    if new == current:
        raise SystemExit(f"新版本号与当前版本相同（{current}），无需升级")

    items = note_items(args.note)
    print(f"版本号: {current} -> {new}")
    for item in items:
        print(f"  - {item}")

    if args.dry_run:
        print("（--dry-run，未修改文件）")
        return 0

    update_pyproject(new)
    update_config(new)
    update_changelog(new, items)
    print(f"已更新 {PYPROJECT.relative_to(ROOT)}、{CONFIG_PY.relative_to(ROOT)}、"
          f"{CHANGELOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
