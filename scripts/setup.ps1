# Stage A has no pip dependencies. Verify the tools already installed.
& (Join-Path $PSScriptRoot 'doctor.ps1') --quality preview
exit $LASTEXITCODE
