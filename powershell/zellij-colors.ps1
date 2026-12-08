# Run before Starship: existing Zellij servers can retain noninteractive env vars.
if ($env:ZELLIJ_SESSION_NAME -or $env:ZELLIJ) {
    Remove-Item Env:NO_COLOR -ErrorAction SilentlyContinue
    if (-not $env:TERM -or $env:TERM -eq 'dumb') {
        $env:TERM = 'xterm-256color'
    }
    if (-not $env:COLORTERM) {
        $env:COLORTERM = 'truecolor'
    }
    if ($PSStyle) {
        $PSStyle.OutputRendering = 'Ansi'
    }
}
