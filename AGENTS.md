# 仓库约定（写给 AI 代理）

## 上传代码 = 同时更新版本号和更新日志

每次要把代码提交并推送到远端（用户说“上传代码 / 发布 / 推送”等）时，必须一起更新
版本号与 `CHANGELOG.md`，不能只推代码。

**一条命令完成（推荐）**：

```powershell
pwsh scripts\release.ps1 -Note "本次更改说明（可多行、可；分隔多条）"
```

它会：升 patch 版本 → 同步 `pyproject.toml` 与 `src/config.py` → 往 `CHANGELOG.md`
插入带日期的新版本记录 → 提交 → 打注解 tag `vX.Y.Z` → 推送到 origin。

**分步做法**（需要把版本改动并入同一个功能提交时）：

```powershell
python scripts\bump_version.py --note "本次更改说明"          # 默认 patch
python scripts\bump_version.py --part minor --note "..."      # 加功能
python scripts\bump_version.py --part major --note "..."      # 不兼容改动
```

然后把 `pyproject.toml`、`src/config.py`、`CHANGELOG.md` 连同代码改动一起提交，
再 `git tag -a vX.Y.Z -m vX.Y.Z` 并 `git push origin HEAD vX.Y.Z`。

## 硬性规则

- 版本号唯一来源是 `pyproject.toml` 的 `[project].version`；`src/config.py` 的
  `version` 必须与之保持一致（脚本已自动同步）。
- `CHANGELOG.md` 顶部始终保留 `## [Unreleased]` 段，新版本记录插在它下面；
  内容写给用户看（修了什么、加了什么），不要写“update code”这类空话。
- 版本级别：修 bug 用 patch，新增功能用 minor，不兼容改动用 major。
- 不要移动、重命名或删除已经推送的 tag。
- 提交信息用中文，描述本次改动；历史提交都是这个风格。
