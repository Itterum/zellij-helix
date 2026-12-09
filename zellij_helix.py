#!/usr/bin/env python3
"""Codex + Yazi in Zellij, with an optional Helix editor and Git diff."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
PLUGIN_DIR = ROOT / "zellij" / "plugins"
EDITOR_LABEL = "zellij-helix:editor"
DIFF_LABEL = "zellij-helix:diff"
LAZYGIT_LABEL = "zellij-helix:lazygit"
CODEX_HOMES = {"work": ".codex", "personal": ".codex-personal"}



def open_command(paths):
    # Reject names that cannot be passed in a quoted Helix command. Double percent
    # prevents Helix from interpreting a file name as an editor/shell expansion.
    if not paths or any('"' in p or any(ord(c) < 32 for c in p) for p in paths):
        raise ValueError("Invalid file name")
    return ':open -- ' + ' '.join('"' + p.replace('%', '%%') + '"' for p in paths)


def codex_command():
    program = shutil.which("codex")
    if not program:
        raise RuntimeError("codex is not on PATH")
    if Path(program).suffix.lower() in {".cmd", ".bat"}:
        # npm's .cmd shim cannot be started directly by CreateProcess.
        script = Path(program).parent / "node_modules/@openai/codex/bin/codex.js"
        node = shutil.which("node")
        if node and script.is_file():
            return [node, str(script)]
        return ["pwsh.exe", "-NoProfile", "-Command", "& '" + program.replace("'", "''") + "'"]
    return [program]


def git_diff(path):
    path = Path(path).resolve()
    exists = path.is_file()
    if path.exists() and not exists:
        raise ValueError("Select a file to view its diff")
    directory = next((parent for parent in path.parents if parent.is_dir()), None)
    if directory is None:
        raise ValueError(f"File does not exist: {path}")
    command = ["git", "--literal-pathspecs", "-c", "core.quotepath=false", "-C", str(directory)]
    def run(*args):
        return subprocess.run(command + list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    root = run("rev-parse", "--show-toplevel")
    if root.returncode:
        raise RuntimeError("This file is not in a Git repository: " + root.stderr.strip())
    head = run("rev-parse", "--verify", "HEAD")
    tracked = run("ls-files", "--error-unmatch", "--", str(path))
    in_head = head.returncode == 0 and bool(run("ls-tree", "--name-only", "HEAD", "--", str(path)).stdout)
    if not exists and not in_head:
        if head.returncode != 0 and tracked.returncode == 0:
            return "No saved content: file is absent and this repository has no HEAD yet.\n"
        raise ValueError(f"File does not exist in the working tree or HEAD: {path}")
    flags = ["--no-pager", "diff", "--no-ext-diff", "--no-textconv", "--color=always"]
    if head.returncode == 0 and (tracked.returncode == 0 or in_head):
        result = run(*flags, "HEAD", "--", str(path))
    else:
        result = run(*flags, "--no-index", "--", os.devnull, str(path))
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.strip())
    relative = os.path.relpath(path, root.stdout.strip())
    return f"Changes against HEAD (saved files): {relative}\n\n" + (result.stdout or "No changes relative to HEAD.\n")


def diff_command(key, paths):
    if len(paths) != 1:
        raise ValueError("Select one file for diff")
    content = git_diff(paths[0])
    cache_base = (os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) if os.name == "nt" else (
        os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    )
    cache = Path(cache_base) / "zellij-helix/diffs"
    cache.mkdir(parents=True, exist_ok=True)
    snapshot = cache / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".patch")
    snapshot.write_text(content, encoding="utf-8")
    program = shutil.which("less")
    if not program:
        raise RuntimeError("less is not on PATH (it is included with Git for Windows)")
    return [program, "-R", "-+F", "--", str(snapshot)]


def codex_home(profile=None):
    if profile is not None:
        if profile not in CODEX_HOMES:
            raise ValueError(f"Unknown Codex profile: {profile}")
        home = Path.home() / CODEX_HOMES[profile]
        if not home.is_dir():
            raise ValueError(f"Codex home does not exist: {home}. Set up this configuration first.")
    else:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    return home.resolve()


def zellij(*args, session=None, as_json=False):
    session = session or os.environ.get("ZELLIJ_SESSION_NAME")
    if not session:
        raise RuntimeError("No Zellij session. Run inside Zellij or select --session NAME.")
    environment = dict(os.environ)
    # Native Zellij prioritizes the inherited ID over --session. Always target
    # the selected name, including when called from a different session.
    environment.pop("ZELLIJ_SESSION_ID", None)
    result = subprocess.run(
        [shutil.which("zellij") or "zellij", "--session", session, "action", *args],
        capture_output=True, encoding="utf-8", errors="replace", timeout=20, env=environment,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout) if as_json else result.stdout.strip()


def pane_id(pane):
    return "terminal_" + str(pane["id"])


def selected_profile(session, explicit):
    if explicit is not None:
        codex_home(explicit)  # Validate before creating a tab.
        return explicit
    if session in CODEX_HOMES and (Path.home() / CODEX_HOMES[session]).is_dir():
        return session
    return None


def terminal_environment():
    """Interactive sessions must not inherit a tool runner's monochrome output."""
    environment = dict(os.environ)
    environment.pop("NO_COLOR", None)
    if not environment.get("TERM") or environment["TERM"] == "dumb":
        environment["TERM"] = "xterm-256color"
    if not environment.get("COLORTERM"):
        environment["COLORTERM"] = "truecolor"
    return environment


def doctor(directory=".", session=None, editor=False, profile=None):
    """Report local prerequisites without creating panes or changing configuration."""
    counts = {"OK": 0, "WARN": 0, "ERROR": 0}
    def report(status, message):
        counts[status] += 1
        print(f"[{status}] {message}")
    def probe(command):
        try:
            result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=5)
        except subprocess.TimeoutExpired:
            raise RuntimeError("timed out after 5 seconds") from None
        output = (result.stdout or result.stderr).strip()
        if result.returncode or not output:
            raise RuntimeError(output.splitlines()[0][:200] if output else "no version output")
        return output

    print(f"zellij-helix doctor ({'editor' if editor else 'agent'} mode)")
    report("OK" if sys.version_info >= (3, 10) else "ERROR",
           f"Python {sys.version.split()[0]}: {sys.executable} (requires 3.10+)")
    project = Path(directory).resolve()
    report("OK" if project.is_dir() else "ERROR", f"Project directory: {project}")
    if editor and profile:
        report("ERROR", "--profile selects Codex configuration and cannot be used with --editor")
    if not editor:
        session = session or os.environ.get("ZELLIJ_SESSION_NAME") or project.name or "workspace"
        try:
            chosen = selected_profile(session, profile)
            home = codex_home(chosen)
            if home.exists() and not home.is_dir():
                raise ValueError(f"{home} is not a directory")
            source = chosen or ("CODEX_HOME" if os.environ.get("CODEX_HOME") else "default")
            report("OK" if home.is_dir() else "WARN", f"Codex home ({source}): {home}" +
                   ("" if home.is_dir() else " (missing; set up Codex before use)"))
            config = home / "config.toml"
            report("OK", f"Codex config: {config}" + ("" if config.is_file() else " (absent; defaults apply)"))
        except (OSError, ValueError) as error:
            report("ERROR", f"Codex home: {error}")

    tools = (("zellij", True, "workspace"), ("yazi", True, "file browser"),
             ("git", True, "Git integration"), ("codex", not editor, "agent mode"),
             ("hx", editor, "Helix editing"), ("less", False, "g x diff"),
             ("lazygit", False, "g l Git interface"))
    for name, required, purpose in tools:
        failure = "ERROR" if required else "WARN"
        program = shutil.which(name)
        if not program:
            hint = " (included with Git for Windows)" if name == "less" and os.name == "nt" else ""
            report(failure, f"{name}: not on PATH; install it for {purpose}{hint}")
            continue
        if os.name != "nt" and Path(program).suffix.lower() in {".exe", ".cmd", ".bat"}:
            report(failure, f"{name}: {program}; install a native Linux tool for WSL")
            continue
        try:
            command = codex_command() if name == "codex" else [program]
            output = probe([*command, "--version"])
            version = re.search(r"\b(\d+)\.(\d+)\.(\d+)", output)
            if version is None and not (name == "less" and re.search(r"^less\s+\d+", output, re.MULTILINE)):
                raise RuntimeError("unrecognized version output: " + output.splitlines()[0][:120])
            detail = version.group(0) if version else output.splitlines()[0][:120]
            status, hint = "OK", ""
            if name == "zellij" and (version is None or tuple(map(int, version.groups())) < (0, 46, 1)):
                status, hint = "ERROR", "; requires Zellij 0.46.1+"
            elif name == "yazi" and (version is None or version.group(0) != "26.9.1"):
                status, hint = "WARN", "; bundled plugins were tested with Yazi 26.9.1"
            report(status, f"{name}: {detail} -- {program}{hint}")
        except (OSError, RuntimeError) as error:
            report(failure, f"{name}: {error} -- {program}")
            continue
        if name == "zellij":
            try:
                setup = probe([program, "setup", "--check"])
                path = re.search(r'^\[LOOKING FOR CONFIG FILE FROM\]:\s*"(.+)"', setup, re.MULTILINE)
                if path:
                    config = Path(path.group(1))
                    report("OK", f"Zellij config: {config}" +
                           ("" if config.is_file() else " (absent; defaults apply)"))
                else:
                    report("WARN", "Zellij config path unavailable; run zellij setup --check")
            except (OSError, RuntimeError) as error:
                report("ERROR", f"Zellij configuration check: {error}")

    yazi = ROOT / "yazi"
    files = ("yazi.toml", "keymap.toml", "theme.toml", "init.lua",
             "plugins/git.yazi/main.lua", "plugins/zellij-open.yazi/main.lua",
             "plugins/vcs-files.yazi/main.lua", "plugins/jump-to-char.yazi/main.lua")
    missing = [name for name in files if not (yazi / name).is_file()]
    report("ERROR" if missing else "OK", f"Bundled Yazi config: {yazi}" +
           ("; missing: " + ", ".join(missing) if missing else ""))
    config_base = (Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") if os.name == "nt"
                   else Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"))
    config = config_base / "helix/config.toml"
    report("OK", f"Helix config: {config}" + ("" if config.is_file() else " (absent; defaults apply)"))
    print(f"\n{counts['ERROR']} error(s), {counts['WARN']} warning(s). " +
          ("Fix errors before launching." if counts["ERROR"] else "Launch prerequisites are available."))
    return 1 if counts["ERROR"] else 0


def layout(directory, editor=False, profile=None):
    """Quote KDL strings as JSON; commands and paths never pass through a shell."""
    directory = str(directory)
    script = str(Path(__file__).resolve())
    primary = [script, "--internal-pane", "primary"]
    if not editor:
        primary += ["--codex-home", str(codex_home(profile))]
    primary += [directory, "--", *( [shutil.which("hx")] if editor else codex_command())]
    files = [script, "--internal-pane", "files", "--yazi", shutil.which("yazi")]
    if editor:
        files += ["--editor"]
    files += [directory]
    title = "Helix + Yazi" if editor else "Codex + Yazi" + (f" [{profile}]" if profile else "")
    quote = lambda value: json.dumps(str(value), ensure_ascii=False)
    def pane(name, size, args, focus=False):
        return (f'        pane name={quote(name)} size="{size}%" command={quote(sys.executable)} '
                f'close_on_exit=true focus={str(focus).lower()} {{\n'
                f'            args {" ".join(quote(arg) for arg in args)}\n        }}\n')
    sidebar = PLUGIN_DIR / "session-sidebar.wasm"
    return (f'layout {{\n    tab name={quote(title)} cwd={quote(directory)} {{\n'
            '        pane size=1 borderless=true {\n            plugin location="tab-bar"\n        }\n'
            '        pane split_direction="vertical" {\n'
            + (f'            pane name="Sessions" size=24 borderless=true {{\n'
               f'                plugin location={quote("file:" + sidebar.as_posix())} {{\n'
               f'                    zellij_command {quote(shutil.which("zellij") or "zellij")}\n'
               f'                }}\n'
               f'            }}\n' if sidebar.is_file() else '')
            + '            pane split_direction="vertical" {\n'
            + pane("Helix" if editor else "Codex", 75, primary, True)
            + pane("Files", 25, files)
            + '            }\n        }\n'
            + '        pane size=1 borderless=true {\n            plugin location="status-bar"\n        }\n'
            + '    }\n}\n')


def launch(directory, session=None, editor=False, profile=None):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Choose a project directory")
    if editor and profile:
        raise ValueError("--profile selects Codex configuration and cannot be used with --editor")
    for program in ("zellij", "yazi", *(('hx',) if editor else ())):
        if not shutil.which(program):
            raise RuntimeError(f"{program} is not on PATH")
    session = session or os.environ.get("ZELLIJ_SESSION_NAME") or directory.name or "workspace"
    profile = None if editor else selected_profile(session, profile)
    kdl = layout(directory, editor=editor, profile=profile)
    if os.environ.get("ZELLIJ_SESSION_NAME"):
        tab = zellij("new-tab", "--layout-string", kdl, session=session)
        return {"session": session, "tab": tab}
    program = shutil.which("zellij")
    active = subprocess.run([program, "--session", session, "action", "list-tabs", "--json"],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    if active.returncode == 0 and active.stdout.strip():
        zellij("new-tab", "--layout-string", kdl, session=session)
        command = [program, "attach", session]
    else:
        saved = subprocess.run([program, "list-sessions", "--short", "--no-formatting"],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=20)
        if saved.returncode == 0 and session in saved.stdout.splitlines():
            # Keep a saved session's panes and add the requested workspace; a
            # layout passed straight to attach is ignored during resurrection.
            restored = subprocess.run([program, "attach", "--create-background", session],
                                      capture_output=True, encoding="utf-8", errors="replace", timeout=20,
                                      env=terminal_environment())
            if restored.returncode:
                raise RuntimeError(restored.stderr.strip() or restored.stdout.strip())
            zellij("new-tab", "--layout-string", kdl, session=session)
            command = [program, "attach", session]
        else:
            command = [program, "--layout-string", kdl, "attach", "--create", session]
    result = subprocess.run(command, env=terminal_environment())
    if result.returncode:
        raise RuntimeError(f"Zellij exited with code {result.returncode}")
    return {"session": session}


def open_files(block, paths):
    command = open_command(paths)
    zellij("send-keys", "--pane-id", block, "Esc", "Esc")
    zellij("send-keys", "--pane-id", block, ":")
    zellij("paste", "--pane-id", block, command[1:])
    zellij("send-keys", "--pane-id", block, "Enter")


def review_file(anchor, paths, mode="edit"):
    panes = [p for p in zellij("list-panes", "--json", as_json=True) if not p["is_plugin"]]
    anchor = "terminal_" + str(anchor).removeprefix("terminal_")
    primary = next((p for p in panes if pane_id(p) == anchor and not p["exited"]), None)
    if primary is None:
        raise RuntimeError("The linked Zellij workspace pane is no longer available")
    label = {"edit": EDITOR_LABEL, "diff": DIFF_LABEL, "lazygit": LAZYGIT_LABEL}[mode]
    floating = mode != "edit"
    tool = next((p for p in panes if p["tab_id"] == primary["tab_id"]
                 and p["title"] == label and not p["exited"]), None)
    if mode == "edit" and os.environ.get("ZELLIJ_HELIX_EDITOR") == "1":
        tool = primary
    if mode == "diff":
        key = f"zellij:{os.environ.get('ZELLIJ_SESSION_NAME')}:{anchor}"
        command = diff_command(key, paths)
    elif mode == "lazygit":
        program = shutil.which("lazygit")
        if not program:
            raise RuntimeError("lazygit is not on PATH. Install it to use g l.")
        command = [program]
    else:
        open_command(paths)
        program = shutil.which("hx")
        if not program:
            raise RuntimeError("hx is not on PATH")
        command = [program, *paths]
    if tool is not None:
        block = pane_id(tool)
        if mode == "edit":
            open_files(block, paths)
        elif mode == "diff":
            zellij("send-keys", "--pane-id", block, "Ctrl g", "R", "g")
    else:
        zellij("focus-pane-id", anchor)
        placement = (["--floating", "--x", "5%", "--y", "5%", "--width", "90%", "--height", "90%"]
                     if floating else ["--direction", "down"])
        block = zellij("new-pane", "--tab-id", str(primary["tab_id"]), *placement,
                       "--name", label, "--close-on-exit", "--no-focus", "--cwd",
                       (str(Path(paths[0]).resolve()) if mode == "lazygit" else
                        primary.get("pane_cwd") or str(Path(paths[0]).parent)), "--", *command)
    if floating and tool is not None:
        # Also migrate diff panes opened before floating tools were introduced.
        if tool["is_fullscreen"]:
            zellij("toggle-fullscreen", "--pane-id", block)
        if not tool["is_floating"]:
            zellij("toggle-pane-embed-or-floating", "--pane-id", block)
            zellij("change-floating-pane-coordinates", "--pane-id", block,
                   "--x", "5%", "--y", "5%", "--width", "90%", "--height", "90%")
    zellij("focus-pane-id", block)
    if not floating and block != anchor:
        current = next(p for p in zellij("list-panes", "--json", as_json=True)
                       if not p["is_plugin"] and pane_id(p) == block)
        if not current["is_fullscreen"]:
            zellij("toggle-fullscreen", "--pane-id", block)
    return block


def run_pane():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("primary", "files"))
    parser.add_argument("--codex-home")
    parser.add_argument("--yazi")
    parser.add_argument("--anchor")
    parser.add_argument("--editor", action="store_true")
    parser.add_argument("directory")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    # An outer Rex terminal must not advertise itself as the inner workspace.
    environment = {k: v for k, v in os.environ.items() if not k.startswith("REX_")}
    if args.role == "primary":
        if args.codex_home:
            environment["CODEX_HOME"] = args.codex_home
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
    else:
        own = str(os.environ["ZELLIJ_PANE_ID"]).removeprefix("terminal_")
        end = time.monotonic() + 10
        while True:
            panes = [p for p in zellij("list-panes", "--json", as_json=True) if not p["is_plugin"]]
            sidebar = next((p for p in panes if str(p["id"]) == own), None)
            others = [] if sidebar is None else [p for p in panes if p["tab_id"] == sidebar["tab_id"] and str(p["id"]) != own]
            if args.anchor:
                requested = args.anchor.removeprefix("terminal_")
                others = [p for p in others if str(p["id"]) == requested and not p["exited"]]
            elif len(others) > 1:
                originals = [p for p in others if "zellij_helix.py" in (p.get("terminal_command") or "")
                             and "--internal-pane primary" in (p.get("terminal_command") or "")]
                if originals:
                    others = originals
            if len(others) == 1:
                break
            if time.monotonic() >= end:
                raise RuntimeError("Could not find the primary pane in the new Zellij tab")
            time.sleep(0.05)
        environment.update({
            "YAZI_CONFIG_HOME": str(ROOT / "yazi"),
            "ZELLIJ_HELIX_ANCHOR": pane_id(others[0]),
            "ZELLIJ_HELIX_EDITOR": "1" if args.editor else "0",
            "ZELLIJ_HELIX_SCRIPT": str(ROOT / "zellij_helix.py"),
            "ZELLIJ_HELIX_PYTHON": sys.executable,
        })
        command = [args.yazi, args.directory]
    os.chdir(args.directory)
    if os.environ.get("ZELLIJ_SESSION_NAME") and os.environ.get("ZELLIJ_PANE_ID") is not None:
        # Persist the bootstrap, including the profile and bridge setup, rather
        # than letting resurrection start a bare Codex/Helix/Yazi process.
        bootstrap = list(sys.argv[1:])
        if args.role == "files" and "--anchor" in bootstrap:
            index = bootstrap.index("--anchor")
            del bootstrap[index:index + 2]  # Pane IDs may change on resurrection.
        zellij("set-resurrect-command", "--pane-id", os.environ["ZELLIJ_PANE_ID"],
               "--cwd", os.getcwd(), "--", sys.executable, str(ROOT / "zellij_helix.py"),
               "--internal-pane", *bootstrap)
    if os.name == "nt":
        # Windows exec starts a replacement child but exits this process. Keep
        # the wrapper alive so Zellij does not close its pane under that child.
        raise SystemExit(subprocess.call(command, env=environment))
    os.execvpe(command[0], command, environment)


def main():
    diagnosing = sys.argv[1:2] == ["doctor"]
    parser = argparse.ArgumentParser(
        prog="zellij-helix doctor" if diagnosing else None,
        description="Check local tools and configuration without launching a workspace." if diagnosing else __doc__,
        epilog=None if diagnosing else "Run zellij-helix doctor [DIRECTORY] to check your setup.")
    parser.add_argument("directory", nargs="?", default=".")
    parser.add_argument("--session", help="Zellij session name (current session or project directory name by default)")
    parser.add_argument("--editor", action="store_true", help="start with Helix instead of Codex")
    parser.add_argument("--profile", "-p", choices=CODEX_HOMES, help="Codex home: work=~/.codex, personal=~/.codex-personal")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--open", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    actions.add_argument("--diff", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    actions.add_argument("--lazygit", metavar="DIRECTORY", help=argparse.SUPPRESS)
    args = parser.parse_args(sys.argv[2:] if diagnosing else None)
    try:
        if diagnosing:
            if args.open or args.diff or args.lazygit is not None:
                parser.error("doctor cannot be combined with file actions")
            return doctor(args.directory, session=args.session, editor=args.editor, profile=args.profile)
        if args.open or args.diff or args.lazygit is not None:
            anchor = os.environ.get("ZELLIJ_HELIX_ANCHOR")
            if not anchor:
                raise RuntimeError("No linked workspace pane. Launch Yazi through zellij-helix.")
            if args.lazygit is not None:
                review_file(anchor, [args.lazygit], mode="lazygit")
            else:
                review_file(anchor, args.open or args.diff, mode="diff" if args.diff else "edit")
        else:
            print(json.dumps(launch(args.directory, args.session, editor=args.editor, profile=args.profile), indent=2))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--internal-pane"]:
        del sys.argv[1]
        run_pane()
    else:
        sys.exit(main())
