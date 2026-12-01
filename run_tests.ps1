$ErrorActionPreference = 'Stop'
$taskPython = if (Test-Path "$PSScriptRoot\.venv\Scripts\python.exe") {
    "$PSScriptRoot\.venv\Scripts\python.exe"
} else {
    'python'
}
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $PSScriptRoot

Push-Location $PSScriptRoot
try {
    & $taskPython -m unittest discover -s tests -p "Test*.py" -v
    if ($LASTEXITCODE -ne 0) {
        throw "Tests failed"
    }
    Write-Host "全部测试通过"
} finally {
    Pop-Location
}
