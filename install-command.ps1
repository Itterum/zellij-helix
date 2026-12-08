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
Write-Host 'Restart other open terminals/Rex to refresh their PATH.'
