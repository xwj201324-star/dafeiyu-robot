#requires -Version 5.1
<#
  Apply the README patch for dsh-flash-presets.
  Rules live in readme-patch.json (UTF-8); this script stays ASCII so it
  parses correctly under both Windows PowerShell 5.1 and PowerShell 7.

  Usage:
    powershell -NoProfile -ExecutionPolicy Bypass -File .\apply-readme.ps1 -RepoPath D:\path\to\dsh-flash-presets
    pwsh -File .\apply-readme.ps1 -RepoPath D:\path\to\dsh-flash-presets

  Idempotent: files that already contain the new text are skipped.
  Exits 1 if any file could not be patched cleanly.
#>
param(
    [string]$RepoPath = ".",
    [string]$Config = (Join-Path $PSScriptRoot "readme-patch.json")
)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$script:failed = 0

function Read-Text([string]$p) { [System.IO.File]::ReadAllText($p, [System.Text.Encoding]::UTF8) }
function Write-Text([string]$p, [string]$t) { [System.IO.File]::WriteAllText($p, $t, $utf8) }

function Invoke-PatchFile {
    param([string]$Path, [object[]]$Rules)

    $name = Split-Path $Path -Leaf
    if (-not (Test-Path -LiteralPath $Path)) { Write-Host "[SKIP] $name not found" -ForegroundColor Yellow; return }

    $text = Read-Text $Path
    $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $orig = $text

    foreach ($rule in $Rules) {
        $id = [string]$rule.id
        $guard = [string]$rule.guard
        $old = ([string]$rule.old) -replace "`n", $nl
        $new = ([string]$rule.new) -replace "`n", $nl

        if ($guard -and $text.Contains($guard)) {
            Write-Host "[DONE EARLIER] $name :: $id" -ForegroundColor DarkGray
            continue
        }
        $count = ([regex]::Matches($text, [regex]::Escape($old))).Count
        if ($count -ne 1) {
            Write-Host "[FAIL] $name :: $id anchor matched $count times (expected 1); file left untouched" -ForegroundColor Red
            $script:failed++
            return
        }
        $text = $text.Replace($old, $new)
        Write-Host "[PATCHED] $name :: $id" -ForegroundColor Green
    }

    if ($text -ne $orig) {
        Write-Text $Path $text
        Write-Host "[SAVED] $Path" -ForegroundColor Cyan
    }
    else {
        Write-Host "[NO CHANGE] $name" -ForegroundColor DarkGray
    }
}

$spec = (Read-Text $Config) | ConvertFrom-Json
foreach ($f in $spec.files) {
    Invoke-PatchFile -Path (Join-Path $RepoPath $f.path) -Rules $f.rules
}

if ($script:failed -gt 0) {
    Write-Host "`n$($script:failed) file(s) not patched - review manually." -ForegroundColor Red
    exit 1
}
Write-Host "`nAll good. Run 'git diff' to review, then commit." -ForegroundColor Cyan
