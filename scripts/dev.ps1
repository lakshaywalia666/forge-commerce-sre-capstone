$ErrorActionPreference = 'Stop'
$forgeProjectRoot = Split-Path -Parent $PSScriptRoot
$forgeNodeCommand = Get-Command node -ErrorAction SilentlyContinue
$forgeNodeExecutable = if ($forgeNodeCommand) { $forgeNodeCommand.Source } else { Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe' }
if (-not (Test-Path -LiteralPath $forgeNodeExecutable -PathType Leaf)) {
    throw 'Install Node.js 22.12+ or 24 LTS, then run this script again.'
}
Push-Location -LiteralPath $forgeProjectRoot
try {
    & $forgeNodeExecutable (Join-Path $PSScriptRoot 'dev.mjs')
    if ($LASTEXITCODE -ne 0) { throw "Forge development server exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
