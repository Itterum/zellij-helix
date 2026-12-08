#!/usr/bin/env python3
"""Codex + Yazi in Zellij, with an optional Helix editor and Git diff."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
EDITOR_LABEL = "zellij-helix:editor"
DIFF_LABEL = "zellij-helix:diff"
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
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Select a file to view its diff")
    command = ["git", "--literal-pathspecs", "-c", "core.quotepath=false", "-C", str(path.parent)]
    def run(*args):
        return subprocess.run(command + list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    root = run("rev-parse", "--show-toplevel")
    if root.returncode:
        raise RuntimeError("This file is not in a Git repository: " + root.stderr.strip())
    head = run("rev-parse", "--verify", "HEAD")
    tracked = run("ls-files", "--error-unmatch", "--", str(path))
    flags = ["--no-pager", "diff", "--no-ext-diff", "--no-textconv", "--color=always"]
    if head.returncode == 0 and tracked.returncode == 0:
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
    result = subprocess.run(
        [shutil.which("zellij") or "zellij", "--session", session, "action", *args],
        capture_output=True, encoding="utf-8", errors="replace", timeout=20,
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
    return (f'layout {{\n    tab name={quote(title)} cwd={quote(directory)} {{\n'
            '        pane split_direction="vertical" {\n'
            + pane("Helix" if editor else "Codex", 75, primary, True)
            + pane("Files", 25, files)
            + '        }\n    }\n}\n')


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
                                      capture_output=True, encoding="utf-8", errors="replace", timeout=20)
            if restored.returncode:
                raise RuntimeError(restored.stderr.strip() or restored.stdout.strip())
            zellij("new-tab", "--layout-string", kdl, session=session)
            command = [program, "attach", session]
        else:
            command = [program, "--layout-string", kdl, "attach", "--create", session]
    result = subprocess.run(command)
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
    label = EDITOR_LABEL if mode == "edit" else DIFF_LABEL
    tool = next((p for p in panes if p["tab_id"] == primary["tab_id"]
                 and p["title"] == label and not p["exited"]), None)
    if mode == "edit" and os.environ.get("ZELLIJ_HELIX_EDITOR") == "1":
        tool = primary
    if mode == "diff":
        key = f"zellij:{os.environ.get('ZELLIJ_SESSION_NAME')}:{anchor}"
        command = diff_command(key, paths)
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
        else:
            zellij("send-keys", "--pane-id", block, "Ctrl g", "R", "g")
    else:
        zellij("focus-pane-id", anchor)
        block = zellij("new-pane", "--tab-id", str(primary["tab_id"]), "--direction", "down",
                       "--name", label, "--close-on-exit", "--no-focus", "--cwd",
                       primary.get("pane_cwd") or str(Path(paths[0]).parent), "--", *command)
    zellij("focus-pane-id", block)
    if block != anchor:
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default=".")
    parser.add_argument("--session", help="Zellij session name (current session or project directory name by default)")
    parser.add_argument("--editor", action="store_true", help="start with Helix instead of Codex")
    parser.add_argument("--profile", "-p", choices=CODEX_HOMES, help="Codex home: work=~/.codex, personal=~/.codex-personal")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--open", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    actions.add_argument("--diff", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.open or args.diff:
            anchor = os.environ.get("ZELLIJ_HELIX_ANCHOR")
            if not anchor:
                raise RuntimeError("No linked workspace pane. Launch Yazi through zellij-helix.")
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
