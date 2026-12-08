#!/bin/sh
set -eu

repo=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
bin="$HOME/.local/bin"
mkdir -p "$bin"
if [ -e "$bin/zellij-helix" ] && [ ! -L "$bin/zellij-helix" ]; then
    printf '%s\n' "Refusing to replace existing file: $bin/zellij-helix" >&2
    exit 1
fi
chmod +x "$repo/zellij_helix.py"
ln -sfn "$repo/zellij_helix.py" "$bin/zellij-helix"
printf '%s\n' 'Installed: zellij-helix .' 'Ensure ~/.local/bin is on PATH; keep this checkout on disk.'
