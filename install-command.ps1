param([switch]$ConfigurePowerShell)

$ErrorActionPreference = 'Stop'

# The command stays beside the Python script. Run again after moving the repo.
$repoPath = $PSScriptRoot
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$userEntries = @($userPath -split ';' | Where-Object { $_ })
if ($repoPath -notin $userEntries) {
    [Environment]::SetEnvironmentVariable('Path', (($userEntries + $repoPath) -join ';'), 'User')
}

if ($repoPath -notin ($env:Path -split ';')) {
    $env:Path += ";$repoPath"
}

Write-Host 'Installed: zellij-helix .'
Write-Host 'Restart other open terminals to refresh their PATH.'

if ($ConfigurePowerShell) {
    $profilePath = $PROFILE.CurrentUserCurrentHost
    $hookPath = (Join-Path $repoPath 'powershell/zellij-colors.ps1').Replace("'", "''")
    $block = @"
# >>> zellij-helix terminal colors >>>
if (Test-Path -LiteralPath '$hookPath') { . '$hookPath' }
# <<< zellij-helix terminal colors <<<

"@
    $previous = if (Test-Path -LiteralPath $profilePath) { [IO.File]::ReadAllText($profilePath) } else { '' }
    $pattern = '(?ms)^# >>> zellij-helix terminal colors >>>\r?\n.*?^# <<< zellij-helix terminal colors <<<\r?\n?'
    $updated = $block + [regex]::Replace($previous, $pattern, '')
    if ($updated -ne $previous) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $profilePath) | Out-Null
        if (Test-Path -LiteralPath $profilePath) {
            Copy-Item -LiteralPath $profilePath -Destination ($profilePath + '.bak-zellij-colors-' + (Get-Date -Format 'yyyyMMdd-HHmmssfff'))
        }
        [IO.File]::WriteAllText($profilePath, $updated, [Text.UTF8Encoding]::new($false))
    }
    Write-Host "Configured Zellij terminal colors in: $profilePath"
}
