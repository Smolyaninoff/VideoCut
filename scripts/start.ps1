# Forward KidsCut CLI arguments, including paths, without evaluating them as code.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$launcher = Get-Command py.exe -ErrorAction SilentlyContinue
$pythonPrefix = @()
if ($launcher) {
    $pythonPrefix = @('-3')
} else {
    $launcher = Get-Command python.exe -ErrorAction SilentlyContinue
}
if (-not $launcher) {
    Write-Error 'Install Python 3.11 or newer and reopen PowerShell.'
}
Push-Location -LiteralPath $root
try {
    & $launcher.Source @pythonPrefix -X utf8 -m kidscut @args
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $exitCode
