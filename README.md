# zellij-helix

**English** | [Русский](README.ru.md)

A small Python/Lua workspace for [Zellij](https://zellij.dev/): Codex on the
left, Yazi on the right, with Helix and Git diff available when needed.
Windows and Linux/WSL2 are supported. This is an early version.

## Requirements

- Python 3.10+ (`python` on Windows, `python3` on Linux), no extra Python packages.
- Zellij 0.46.1+, Yazi and Git on PATH.
- Codex CLI for the default agent layout; Helix (`hx`) for editing.
- `less` for Git diff (included with Git for Windows).

The bundled Yazi plugins are pinned to a revision tested with Yazi 26.9.1.
Install native tools in each environment; Windows executables inherited in
WSL's PATH do not replace Linux dependencies.

## Install and run

Windows:

```powershell
git clone https://github.com/Itterum/zellij-helix.git
cd zellij-helix
.\install-command.ps1
zellij-helix D:\Projects\my-project
```

The installer adds this checkout to your user PATH. Restart other open terminals
to refresh PATH. Keep the checkout on disk; rerun the installer after moving it.

Linux / WSL:

```bash
git clone https://github.com/Itterum/zellij-helix.git ~/dev/zellij-helix
cd ~/dev/zellij-helix
sh install-command.sh
export PATH="$HOME/.local/bin:$PATH" # add to your shell profile if needed
zellij-helix ~/dev/my-project
```

The Linux installer creates a symlink in `~/.local/bin`. Alternatively, run
`python zellij_helix.py PATH` on Windows or `python3 zellij_helix.py PATH` on Linux.

```sh
zellij-helix .                         # Codex + Yazi
zellij-helix . --editor                # Helix + Yazi
zellij-helix . --session work
zellij-helix . --profile personal
```

Outside Zellij the command starts or attaches to a session, creating a workspace
tab. Its default session name is the project directory's name. Inside Zellij,
each launch creates a tab in the current session. A different session selected
from inside Zellij must already exist.

You can use any compatible terminal, or Zellij's own window:
`zellij terminal --create work`, then `zellij-helix .` inside it.

## Everyday use

| Action | Keys / command |
| --- | --- |
| Choose a file in Yazi | `j` / `k` or arrows |
| Open a file / enter a directory | Enter or `o` |
| Create a file / directory | `a`; end the name with `/` for a directory |
| Show selected file's Git diff | `g`, then `x` |
| Show changed / new files in Yazi | `g`, then `v`; Ctrl+S returns to the normal directory |
| Jump to filename's first letter | `g`, then `j`, then the letter |
| Save in Helix / select a buffer | `:w` / Space, then `b` |
| Maximize / restore a pane | Ctrl+P, then `f` |
| Terminal below / to the right | Ctrl+P, then `d` / `r` |
| Session manager / detach | Ctrl+O, then `w` / `d` |
| Lock / unlock Zellij shortcuts | Ctrl+G |
| Open Lazygit from a project terminal | `zellij run --floating --close-on-exit -- lazygit` |

Zellij shortcuts above assume the default keybinding preset. Your global
configuration is used as-is. The launcher does not change terminal settings.

The initial split is 75% / 25%. In agent mode, selecting a file creates or reuses
one Helix pane in that tab and maximizes it. In `--editor` mode, files open in
the existing editor without changing the split. Unsaved buffers are preserved.
Git diff uses one reusable maximized pane. Other programs keep running while
a tool is maximized. Use Ctrl+P, then `f` to return to the layout, or `q` to quit
the diff viewer. Each workspace has its own tab and tools.

Diff compares saved files with HEAD, including staged and unstaged changes;
untracked files are shown as additions. Unsaved Helix buffers are not included.
Press `g`, `x` again to refresh the snapshot. Snapshots are stored under
`%LocalAppData%\zellij-helix\diffs` on Windows or
`${XDG_CACHE_HOME:-~/.cache}/zellij-helix/diffs` on Linux.

Yazi uses the bundled config and [plugins](yazi/plugins/README.md); Helix uses
your existing configuration. File names containing double quotes or control
characters are rejected by the editor bridge.

## Codex profiles

| Session / profile name | Codex home in the current OS |
| --- | --- |
| `work` | `~/.codex` |
| `personal` | `~/.codex-personal` |

A session with one of these exact names selects its directory if it exists.
An explicit `--profile` (`-p`) takes precedence and requires the directory to
exist. Otherwise the calling environment's `CODEX_HOME` is used, falling back
to `~/.codex`. These are home directories, not Codex's own named TOML profiles.

Windows and WSL have separate configuration and authentication. Set up Codex
login in the appropriate environment. The selected home is passed explicitly
to the agent; no credentials are copied. The launcher sends no prompt and adds
no permission bypass flags. `--editor` cannot be combined with `--profile`.

## Optional Python support in Helix

Install Pyright and Ruff, then merge [helix/languages.toml](helix/languages.toml)
into `%AppData%\helix\languages.toml` on Windows or
`~/.config/helix/languages.toml` on Linux, preserving your other languages:

```sh
npm install -g pyright
uv tool install ruff
hx --health python
```

## Development and checks

```sh
python -m unittest -v
```

Real Zellij/Helix/Yazi integration on Linux:

```bash
ZELLIJ_HELIX_INTEGRATION=1 python3 -m unittest -v
```

The integration check uses a Linux PTY and only creates/deletes its own uniquely
named session. Codex is replaced by an idle local process; no model request is
sent. Both layouts, file reuse, unsaved buffers, literal names, diff refresh,
profiles and isolation between tabs are covered. A native Windows smoke check
has also verified Yazi opening files in the existing Helix pane; the full
integration test currently runs on Linux.

## License and origin

[MIT](LICENSE), Copyright (c) 2026 Itterum. This standalone project was extracted
from [rex-helix](https://github.com/Itterum/rex-helix); see [ORIGIN.md](ORIGIN.md).
The Rex integration is developed separately. Bundled Yazi plugins retain their
original copyright notices and MIT licenses.
