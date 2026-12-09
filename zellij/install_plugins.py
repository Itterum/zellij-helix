#!/usr/bin/env python3
"""Install pinned workspace plugins and two Zellij session-mode bindings."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent
PLUGINS = ROOT / "plugins"
RELEASES = (
    ("harpoon", "Nacho114/harpoon", "v0.3.1", "bdeeacd55e023552319ea7f4bd07bef7903b266666f513f6e96f63086dc0baa6"),
)


def with_bindings(text, block):
    marker = "zellij-helix plugins"
    text = re.sub(r"\n[ \t]*// BEGIN " + marker + r"\n.*?// END " + marker + r"\n", "", text, flags=re.S)
    pattern = r"(?m)^([ \t]*keybinds\b[^\n{]*\{)"
    match = re.search(pattern, text)
    if not match:
        text += "\nkeybinds {}\n"
        match = re.search(pattern, text)
    depth = 1
    # Ignore strings and comments when locating the matching closing brace.
    tokens = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]'
    for token in re.finditer(tokens, text[match.end():], flags=re.S):
        value = token.group()
        if value == "{":
            depth += 1
        elif value == "}":
            depth -= 1
            if depth == 0:
                end = match.end() + token.start()
                return text[:end] + block + text[end:]
    raise RuntimeError("Cannot find the end of the Zellij keybinds block")


def with_tab_template(text, layout):
    node = "    tab_template {\n" + "\n".join("        " + line for line in layout.splitlines()) + "\n    }"
    start = re.search(r"(?m)^\s*tab_template\s*\{", text)
    if start:
        depth = 1
        for token in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', text[start.end():], re.S):
            if token.group() == "{": depth += 1
            elif token.group() == "}":
                depth -= 1
                if depth == 0:
                    end = start.end() + token.end()
                    return text[:start.start()] + node + text[end:]
        raise RuntimeError("Cannot find the end of the existing tab_template")
    return text.rstrip() + "\n\n" + node + "\n"


def install():
    PLUGINS.mkdir(parents=True, exist_ok=True)
    for name, repo, version, expected in RELEASES:
        destination = PLUGINS / (name + ".wasm")
        if destination.is_file() and hashlib.sha256(destination.read_bytes()).hexdigest() == expected:
            continue
        url = f"https://github.com/{repo}/releases/download/{version}/{name}.wasm"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError(f"Checksum mismatch: {name}")
        temporary = destination.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(destination)
        print(f"Installed {name} {version}")
    subprocess.run(["cargo", "build", "--locked", "--release", "--target", "wasm32-wasip1"],
                   cwd=ROOT / "session-sidebar", check=True)
    shutil.copy2(ROOT / "session-sidebar/target/wasm32-wasip1/release/session-sidebar.wasm",
                 PLUGINS / "session-sidebar.wasm")
    if os.name == "nt":
        config = Path(os.environ["APPDATA"]) / "Zellij/config/config.kdl"
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "zellij/config.kdl"
    if os.environ.get("ZELLIJ_CONFIG_FILE"):
        config = Path(os.environ["ZELLIJ_CONFIG_FILE"])
    elif os.environ.get("ZELLIJ_CONFIG_DIR"):
        config = Path(os.environ["ZELLIJ_CONFIG_DIR"]) / "config.kdl"
    text = config.read_text(encoding="utf-8") if config.exists() else "keybinds {}\n"
    marker = "zellij-helix plugins"
    # Append inside the existing block so earlier bindings cannot override ours.
    block = f'''\n    // BEGIN {marker}
    session {{
        bind "h" {{
            LaunchOrFocusPlugin "file:{(PLUGINS / 'harpoon.wasm').as_posix()}" {{
                floating true
                move_to_focused_tab true
            }}
            SwitchToMode "Normal"
        }}
        bind "e" {{
            MessagePlugin {{ name "focus_sessions"; }}
            SwitchToMode "Normal"
        }}
    }}
    // END {marker}
'''
    text = with_bindings(text, block)
    primary = r'''            pane name="Terminal" command="C:/Users/PLACEHOLDER" size="76%" {
                args "-NoLogo"
            }
            pane name="Yazi" size="24%" command="C:/PLACEHOLDER/yazi.exe"'''
    if os.name == "nt":
        shell = os.environ.get("COMSPEC", "C:/Windows/System32/cmd.exe").replace("\\", "/")
        main_pane = primary.replace("C:/Users/PLACEHOLDER", shell).replace('args "-NoLogo"', 'args "/K"')
        main_pane = main_pane.replace("C:/PLACEHOLDER/yazi.exe", (shutil.which("yazi") or "yazi").replace("\\", "/"))
    else:
        shell = os.environ.get("SHELL", "/bin/sh").replace('"', '\\"')
        main_pane = f'''            pane name="Terminal" command="{shell}" size="76%"
            pane name="Yazi" command="{shutil.which("yazi") or "yazi"}" size="24%"
            }}'''
    quote = lambda value: json.dumps(str(value), ensure_ascii=False)
    sidebar = f'''        pane split_direction="vertical" {{
            pane name="Sessions" size=24 borderless=true {{
                plugin location={quote("file:" + (PLUGINS / "session-sidebar.wasm").as_posix())} {{
                    zellij_command {quote(shutil.which("zellij") or "zellij")}
                }}
            }}
            pane split_direction="vertical" {{
                {main_pane}
            }}
        }}'''
    bars = '''        pane size=1 borderless=true {
            plugin location="tab-bar"
        }'''
    status_bar = '''        pane size=1 borderless=true {
            plugin location="status-bar"
        }'''
    text = with_tab_template(text, "layout {\n" + bars + "\n" + sidebar + "\n" + status_bar + "\n    }")
    old = config.read_text(encoding="utf-8") if config.exists() else None
    if old != text:
        config.parent.mkdir(parents=True, exist_ok=True)
        if config.exists():
            backup = config.with_name(config.name + ".before-plugins-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
            shutil.copy2(config, backup)
            print(f"Config backup: {backup}")
        config.write_text(text, encoding="utf-8")
    print(f"Plugins ready. Config: {config}")
    print("Ctrl+O, h: Harpoon; Ctrl+O, e: sessions. New workspaces include the session sidebar.")


if __name__ == "__main__":
    try:
        install()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
