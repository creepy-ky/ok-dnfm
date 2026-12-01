# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)，记录格式参考
[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [Unreleased]

## [1.0.0] - 2026-12-02

### 变更

- 基于 ok-script 3.x 重写 MAA-Dnfm 的全部自动化任务，截图与操作全部走 Androws 模拟器 ADB
- 新增 切换-下个角色、批量-角色日常、商城-特别关注、世界-每日喊话、邮件-角色邮件、刷新-神秘商店、分解-装备分解 七类任务
- 批量任务支持按角色勾选子任务
- 新增 scripts/bump_version.py 与 scripts/release.ps1，上传代码时自动升版本号并写入本日志

