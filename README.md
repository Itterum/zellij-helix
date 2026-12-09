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

To keep colors in new PowerShell panes of already-running Zellij sessions:

```powershell
.\install-command.ps1 -ConfigurePowerShell
```

This adds a managed hook before Starship in your current-user PowerShell profile
and backs up the previous profile. Inside Zellij it removes `NO_COLOR`, replaces
missing/`dumb` TERM with `xterm-256color`, and enables ANSI output. Outside Zellij
the hook leaves your environment alone. Run the same option after moving this
checkout. New sessions launched by zellij-helix also get a color-capable environment.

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

## Diagnose your setup

```sh
zellij-helix doctor
zellij-helix doctor . --profile personal
zellij-helix doctor . --editor
```

Doctor reports tool versions and executable paths, the project directory,
the effective Codex home, and configuration paths. It uses the same profile
and `--session` selection rules as launch. It only checks the local setup:
it does not open a workspace, change settings, check authentication, or send
model requests.

`ERROR` blocks the selected mode and returns exit code 1; warnings alone return
0. Helix is required with `--editor`; Codex is required in agent mode. Missing
`less` (diff) or `lazygit` only warns. Yazi versions other than the tested
26.9.1 also warn. Each tool command has a five-second timeout.

`doctor` is reserved as the first argument; use `zellij-helix ./doctor` to
launch a project directory named `doctor`.

## Everyday use

Optional Zellij plugins (Rust/Cargo is needed to build the session sidebar):

```sh
rustup target add wasm32-wasip1
python zellij/install_plugins.py
```

Use `python3` on Linux/WSL. Install separately in each environment. The installer
downloads checksum-pinned [Harpoon v0.3.1](https://github.com/Nacho114/harpoon),
builds this project's small session sidebar, backs up the Zellij config and adds
two session-mode bindings. Set `ZELLIJ_CONFIG_FILE` for a non-default config.
Re-run after moving the checkout. WASM files are local and are not tracked in Git.

New workspaces show sessions on the left, Codex/Helix in the center and Yazi on
the right. Existing tabs retain their layout. `Ctrl+T`, `n` creates a tab with
the session sidebar, terminal and Yazi. Without the sidebar plugin, the original
workspace layout is used.

- `Ctrl+O`, then `e`: focus sessions; `j`/`k` or arrows select, `Enter` switches,
  `Esc` returns to the main pane. Click a session to switch. `*` marks the
  current session. The list includes running and saved sessions and refreshes every five seconds.
- `Ctrl+O`, then `h`: Harpoon opens in a floating pane. `a` bookmarks the
  previously focused pane, `A` adds all panes, `j`/`k` selects a bookmark,
  `Enter` jumps to it, `d` removes the bookmark, `Esc` closes Harpoon.

Approve Zellij's permission prompts with `y` when the plugins first open.
The sidebar reads and changes Zellij state and runs `zellij list-sessions`
directly to refresh the list. It does not invoke a shell, change bindings or select Codex profiles.

| Action | Keys / command |
| --- | --- |
| Choose a file in Yazi | `j` / `k` or arrows |
| Open a file / enter a directory | Enter or `o` |
| Create a file / directory | `a`; end the name with `/` for a directory |
| Show selected file's Git diff in a floating pane | `g`, then `x` |
| Open / return to Lazygit in a floating pane | `g`, then `l` |
| Show changed / new / deleted files in Yazi | `g`, then `v`; Ctrl+S returns to the normal directory |
| Jump to filename's first letter | `g`, then `j`, then the letter |
| Save in Helix / select a buffer | `:w` / Space, then `b` |
| Maximize / restore a pane | Ctrl+P, then `f` |
| Terminal below / to the right | Ctrl+P, then `d` / `r` |
| Session manager / detach | Ctrl+O, then `w` / `d` |
| Lock / unlock Zellij shortcuts | Ctrl+G |

Zellij shortcuts above assume the default keybinding preset. Your global
configuration is used as-is. The launcher does not change terminal settings.

The initial split is 75% / 25%. In agent mode, selecting a file creates or reuses
one Helix pane in that tab and maximizes it. In `--editor` mode, files open in
the existing editor without changing the split. Unsaved buffers are preserved.
Git diff and Lazygit each use a reusable floating pane, centered at 90% of
the tab's width and height. Other programs keep running underneath. Exit
the tool with `q` to close its pane and return to the layout. Ctrl+P, then `w`
hides / shows floating panes without stopping them; the corresponding Yazi
shortcut also brings a hidden tool back. Each workspace has its own tab and tools.

Diff compares saved files with HEAD, including staged and unstaged changes;
untracked files are shown as additions. Unsaved Helix buffers are not included.
Deleted files remain selectable in `g`, `v`; `g`, `x` shows their removed
content, while normal opening displays a notice. The list also works before
the first commit, showing staged additions and untracked files. Renames are
listed as the deleted old path and added new path. Repeat `g`, `v` to refresh.
Press `g`, `x` again to refresh the snapshot. Snapshots are stored under
`%LocalAppData%\zellij-helix\diffs` on Windows or
`${XDG_CACHE_HOME:-~/.cache}/zellij-helix/diffs` on Linux.

Lazygit is optional: install `lazygit` on PATH to use `g`, `l`. It starts
in Yazi's current directory, including when no file is selected. Use its
interface to inspect staged / unstaged changes and manage the repository.
Repeated `g`, `l` returns to the running instance, preserving its state and
repository. To open another repository after navigating Yazi, quit Lazygit
with `q` first, then invoke it again.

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

[GitHub Actions](.github/workflows/tests.yml) runs the portable Python/Git tests
on Windows and Linux with Python 3.10 and 3.14 for pushes and pull requests;
manual runs are also available. Native UI integration remains opt-in below.

```sh
python -m unittest -v
```

Real Zellij/Helix/Yazi integration on Linux:

```bash
ZELLIJ_HELIX_INTEGRATION=1 python3 -m unittest -v
```

Native Windows floating-tool integration:

```powershell
$env:ZELLIJ_HELIX_INTEGRATION = '1'
python -m unittest -v
Remove-Item Env:ZELLIJ_HELIX_INTEGRATION
```

Integration checks need `lazygit` as well as the base tools. Each check only
creates/deletes its own uniquely named session; no model request is sent.
Linux uses a PTY and covers both layouts, file reuse, unsaved buffers, literal
names, profiles and isolation between tabs. Windows checks the Yazi shortcuts,
floating geometry, diff refresh, hidden-pane reuse, closing and reopening.

## License and origin

[MIT](LICENSE), Copyright (c) 2026 Itterum. This standalone project was extracted
from [rex-helix](https://github.com/Itterum/rex-helix); see [ORIGIN.md](ORIGIN.md).
The Rex integration is developed separately. Bundled Yazi plugins retain their
original copyright notices and MIT licenses.
