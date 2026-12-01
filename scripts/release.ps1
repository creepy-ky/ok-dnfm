<#
.SYNOPSIS
    上传代码：自动升级版本号、写 CHANGELOG，然后提交、打版本 tag 并推送。

.DESCRIPTION
    版本号以 pyproject.toml 为准，默认升 patch（1.0.0 -> 1.0.1）；
    同时更新 src/config.py 的 version 并在 CHANGELOG.md 插入本次更改说明。
    完成后创建 vX.Y.Z 注解 tag 并推送到远端。

.PARAMETER Note
    本次更改说明，多行或分号分隔多条。留空时自动取上次 tag 之后的提交标题。

.PARAMETER Part
    升哪一位：patch / minor / major，默认 patch。

.PARAMETER Message
    提交信息，留空时用 Note 第一行，再留空则用 "chore(release): vX.Y.Z"。

.PARAMETER Remote
    发布远端，默认 origin。

.PARAMETER NoPush
    只提交和打 tag，不推送。

.PARAMETER DryRun
    只打印将要升级的版本，不改文件、不提交。

.EXAMPLE
    pwsh scripts\release.ps1 -Note "修复分解任务卡在确认弹窗；新增每日喊话"

.EXAMPLE
    pwsh scripts\release.ps1 -Part minor -Note "批量任务支持按角色勾选" -NoPush
#>
param(
    [string]$Note = "",
    [ValidateSet('patch', 'minor', 'major')][string]$Part = 'patch',
    [string]$Message = "",
    [string]$Remote = "origin",
    [switch]$NoPush,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = if (Test-Path (Join-Path $root '.venv\Scripts\python.exe')) {
    Join-Path $root '.venv\Scripts\python.exe'
} else {
    'python'
}

function Get-LastTag {
    try { return (git describe --tags --abbrev=0 2>$null).Trim() } catch { return $null }
}

$lastTag = Get-LastTag
if (-not $Note) {
    $range = if ($lastTag) { "$lastTag..HEAD" } else { 'HEAD' }
    $subjects = @(git log --no-merges --format=%s $range 2>$null | Where-Object { $_.Trim() })
    if ($subjects.Count -gt 0) {
        $Note = $subjects -join '；'
    } else {
        $Note = '常规更新'
    }
}

$bumpArgs = @('scripts\bump_version.py', "--part", $Part, '--note', $Note)
if ($DryRun) { $bumpArgs += '--dry-run' }
& $python @bumpArgs
if ($LASTEXITCODE -ne 0) { throw "版本号升级失败（exit $LASTEXITCODE）" }

if ($DryRun) {
    Write-Host '（--DryRun，不提交、不推送）'
    return
}

$newVersion = (Select-String -Path 'pyproject.toml' -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
$tag = "v$newVersion"

if (-not $Message) {
    $firstLine = ($Note -split "`n")[0].Trim()
    $Message = if ($firstLine) { $firstLine } else { "chore(release): $tag" }
}

git add -A
if (-not (git diff --cached --name-only)) {
    throw '没有可提交的更改'
}
git commit -q -m $Message
if ($LASTEXITCODE -ne 0) { throw "提交失败（exit $LASTEXITCODE）" }

git tag -a $tag -m $tag
if ($LASTEXITCODE -ne 0) { throw "创建 tag $tag 失败（exit $LASTEXITCODE）" }

if ($NoPush) {
    Write-Host "已提交并打 tag $tag（未推送）"
    return
}

git push $Remote HEAD $tag
if ($LASTEXITCODE -ne 0) { throw "推送失败（exit $LASTEXITCODE）" }

Write-Host "已上传：$tag -> $Remote"
git show --no-patch --decorate --format='%h %d %s' HEAD
