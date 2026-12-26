<#
.SYNOPSIS
    Install project-local FFmpeg and FFprobe without administrator rights.

.DESCRIPTION
    Thin PowerShell 5.1 compatible wrapper around install_ffmpeg.py.
    The Python installer downloads a pinned PyPI wheel, verifies its SHA-256,
    and extracts ffmpeg.exe and ffprobe.exe into .tools/ffmpeg/bin.
    This file is ASCII-only to avoid Windows PowerShell 5.1 encoding issues.
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    $Python = 'python'
}

$Installer = Join-Path $PSScriptRoot 'install_ffmpeg.py'
$InstallerArgs = @($Installer)
if ($Force) {
    $InstallerArgs += '--force'
}

& $Python @InstallerArgs
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
exit 0
