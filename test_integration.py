"""Real tool checks in unique temporary sessions; never use a user's session."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

import zellij_helix as backend
from test_diff import fixture, git


def check_git_changes(case, root, files, panes, screen, keys, wait):
    """Exercise the real Lua listing and bridge in an already isolated session."""
    deleted = root / "0d"
    deleted.write_text("DELETED_FROM_GIT_CHANGES\n", encoding="utf-8")
    git(root, "add", "--", str(deleted))
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "deleted fixture")
    deleted.unlink()
    backend.zellij("focus-pane-id", files)
    keys(files, "g", "v")
    wait(lambda: "0d" in screen(files))
    # Refresh while already viewing the virtual search directory.
    keys(files, "g", "v")
    wait(lambda: "0d" in screen(files))
    keys(files, "g", "g", "Enter")
    wait(lambda: "File" in screen(files))
    case.assertFalse(deleted.exists())
    keys(files, "g", "x")
    diff = backend.pane_id(wait(lambda: next((p for p in panes() if p["title"] == backend.DIFF_LABEL), None)))
    wait(lambda: "-DELETED_FROM_GIT_CHANGES" in screen(diff))
    keys(diff, "q")
    keys(files, "Ctrl s")
    wait(lambda: ".git" in screen(files))

    unborn = root / "unborn"
    unborn.mkdir()
    git(unborn, "init", "-q")
    (unborn / "a").write_text("STAGED_BEFORE_FIRST_COMMIT\n", encoding="utf-8")
    git(unborn, "add", "a")
    (unborn / "new").write_text("UNTRACKED_BEFORE_FIRST_COMMIT\n", encoding="utf-8")
    (unborn / "ю").write_text("UNICODE_BEFORE_FIRST_COMMIT\n", encoding="utf-8")
    # Navigate the same Yazi process into an unborn repository.
    new_files = files
    tab = next(p["tab_id"] for p in panes() if backend.pane_id(p) == files)
    keys(files, "g", "Space")
    keys(files, "Ctrl a", "Ctrl k")
    backend.zellij("paste", "--pane-id", files, str(unborn))
    keys(files, "Enter")
    wait(lambda: "new" in screen(new_files))
    backend.zellij("focus-pane-id", new_files)
    keys(new_files, "g", "v")
    wait(lambda: "Git changes" in screen(new_files))
    wait(lambda: all(name in screen(new_files) for name in ("new", "ю")))
    keys(new_files, "g", "g")
    keys(new_files, "g", "x")
    new_diff = backend.pane_id(wait(lambda: next((p for p in panes() if p["title"] == backend.DIFF_LABEL and p["tab_id"] == tab), None)))
    wait(lambda: "+STAGED_BEFORE_FIRST_COMMIT" in screen(new_diff))
    keys(new_diff, "q")


@unittest.skipUnless(os.environ.get("ZELLIJ_HELIX_INTEGRATION") and os.name == "nt",
                     "requires native Windows Zellij/Helix/Yazi/less/Lazygit")
class WindowsFloatingToolsTests(unittest.TestCase):
    def test_yazi_floating_tools_refresh_reuse_and_close(self):
        with tempfile.TemporaryDirectory(prefix="zellij helix test ", dir=backend.ROOT) as folder:
            root = Path(folder)
            fixture(root)
            session = "zellij-helix-test-" + uuid.uuid4().hex[:10]
            try:
                subprocess.run(["zellij", "--layout-string", backend.layout(root, editor=True),
                                "attach", "--create-background", session],
                               capture_output=True, check=True, timeout=20,
                               env={key: value for key, value in backend.terminal_environment().items()
                                    if not key.startswith("ZELLIJ")},
                               creationflags=subprocess.CREATE_NO_WINDOW)
                with patch.dict(os.environ, {"ZELLIJ_SESSION_NAME": session,
                                             "ZELLIJ_HELIX_EDITOR": "1"}):
                    def panes():
                        return [p for p in backend.zellij("list-panes", "--json", as_json=True)
                                if not p["is_plugin"]]
                    def wait(check):
                        end = time.monotonic() + 12
                        while time.monotonic() < end:
                            try:
                                result = check()
                                if result:
                                    return result
                            except (RuntimeError, ValueError):
                                pass
                            time.sleep(0.1)
                        self.fail("Timed out waiting for floating Git tools: " + repr([
                            (p["title"], screen(backend.pane_id(p))) for p in panes()]))
                    def screen(block):
                        return backend.zellij("dump-screen", "--pane-id", block)
                    def keys(block, *args):
                        backend.zellij("send-keys", "--pane-id", block, *args)
                    def tool(label):
                        return next((p for p in panes() if p["title"] == label), None)
                    wait(lambda: len(panes()) == 2)
                    initial = panes()
                    files = backend.pane_id(next(p for p in initial if p["title"] == "Files"))
                    wait(lambda: "Top" in screen(files))
                    keys(files, "j", "g", "x")
                    diff = backend.pane_id(wait(lambda: tool(backend.DIFF_LABEL)))
                    wait(lambda: "MODIFIED" in screen(diff))
                    current = tool(backend.DIFF_LABEL)
                    self.assertTrue(current["is_floating"])
                    self.assertFalse(current["is_fullscreen"])
                    width = max(p["pane_x"] + p["pane_columns"] for p in initial)
                    self.assertAlmostEqual(current["pane_columns"] / width, 0.9, delta=0.04)
                    self.assertAlmostEqual(current["pane_x"] / width, 0.05, delta=0.03)
                    (root / "a-change.txt").write_text("REFRESHED_DIFF\n")
                    backend.zellij("hide-floating-panes", "--tab-id", str(current["tab_id"]))
                    keys(files, "g", "x")
                    wait(lambda: "REFRESHED_DIFF" in screen(diff))
                    self.assertTrue(tool(backend.DIFF_LABEL)["is_focused"])
                    self.assertEqual(len(panes()), 3)
                    keys(diff, "q")
                    wait(lambda: len(panes()) == 2)
                    keys(files, "g", "l")
                    lazygit = backend.pane_id(wait(lambda: tool(backend.LAZYGIT_LABEL)))
                    wait(lambda: "a-change.txt" in screen(lazygit))
                    self.assertTrue(tool(backend.LAZYGIT_LABEL)["is_floating"])
                    backend.zellij("hide-floating-panes", "--tab-id", str(current["tab_id"]))
                    keys(files, "g", "l")
                    wait(lambda: tool(backend.LAZYGIT_LABEL)["is_focused"])
                    self.assertEqual(len(panes()), 3)
                    keys(lazygit, "q")
                    wait(lambda: len(panes()) == 2)
                    # Closing a tool must permit a fresh invocation from Yazi.
                    keys(files, "g", "x")
                    reopened = backend.pane_id(wait(lambda: tool(backend.DIFF_LABEL)))
                    self.assertNotEqual(reopened, diff)
                    wait(lambda: "REFRESHED_DIFF" in screen(reopened))
                    keys(reopened, "q")
                    wait(lambda: len(panes()) == 2)
                    check_git_changes(self, root, files, panes, screen, keys, wait)
            finally:
                subprocess.run(["zellij", "delete-session", "--force", session],
                               capture_output=True, timeout=20)


@unittest.skipUnless(os.environ.get("ZELLIJ_HELIX_INTEGRATION") and os.name == "posix",
                     "requires Zellij 0.46.1+, native tools and a Linux PTY")
class ZellijIntegrationTests(unittest.TestCase):
    def test_real_editor_agent_diff_profiles_and_tab_isolation(self):
        import fcntl
        import pty
        import struct
        import termios
        with tempfile.TemporaryDirectory(prefix="zellij helix test ", dir=backend.ROOT) as folder:
            root = Path(folder)
            fixture(root)
            special = root / "c it's %sh{bad} файл.txt"
            special.write_text("SPECIAL_FILE\n", encoding="utf-8")
            session = "zellij-helix-test-" + uuid.uuid4().hex[:10]
            kdl = backend.layout(root, editor=True)
            pid, master = pty.fork()
            if pid == 0:
                for key in list(os.environ):
                    if key.startswith("ZELLIJ"):
                        del os.environ[key]
                os.environ["TERM"] = "xterm-256color"
                os.execvp("zellij", ["zellij", "--layout-string", kdl, "attach", "--create", session,
                                      "options", "--show-release-notes", "false", "--show-startup-tips", "false"])
            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 140, 0, 0))
            def drain():
                try:
                    while os.read(master, 65536):
                        pass
                except OSError:
                    pass
            reader = threading.Thread(target=drain, daemon=True)
            reader.start()
            try:
                with patch.dict(os.environ, {"ZELLIJ_SESSION_NAME": session, "ZELLIJ": "1",
                                             "ZELLIJ_HELIX_EDITOR": "1"}):
                    def panes():
                        return [p for p in backend.zellij("list-panes", "--json", as_json=True) if not p["is_plugin"]]
                    def wait(check):
                        end = time.monotonic() + 12
                        last = None
                        while time.monotonic() < end:
                            try:
                                last = check()
                                if last:
                                    return last
                            except (RuntimeError, ValueError, StopIteration, KeyError):
                                pass
                            time.sleep(0.1)
                        self.fail(f"Timed out waiting for Zellij state: {last}")
                    def screen(block):
                        return backend.zellij("dump-screen", "--pane-id", block)
                    def keys(block, *args):
                        backend.zellij("send-keys", "--pane-id", block, *args)
                    wait(lambda: len(panes()) == 2)
                    editor = backend.pane_id(next(p for p in panes() if p["title"] == "Helix"))
                    files = backend.pane_id(next(p for p in panes() if p["title"] == "Files"))
                    wait(lambda: "NORMAL" in screen(editor))
                    wait(lambda: "a-change.txt" in screen(files))
                    initial = panes()
                    self.assertGreater(initial[0]["pane_columns"], initial[1]["pane_columns"] * 2)
                    keys(files, "j", "Enter")
                    wait(lambda: "MODIFIED" in screen(editor))
                    self.assertFalse(next(p for p in panes() if backend.pane_id(p) == editor)["is_fullscreen"])
                    keys(editor, "i")
                    backend.zellij("paste", "--pane-id", editor, "UNSAVED_")
                    keys(editor, "Esc")
                    keys(files, "j", "Enter")
                    wait(lambda: "CLEAN" in screen(editor))
                    self.assertEqual(backend.review_file(editor, [str(root / "a-change.txt")]), editor)
                    wait(lambda: "UNSAVED_MODIFIED" in screen(editor))
                    self.assertEqual(backend.review_file(editor, [str(special)]), editor)
                    wait(lambda: "SPECIAL_FILE" in screen(editor))
                    self.assertEqual(len(panes()), 2)
                    keys(files, "g", "x")
                    wait(lambda: any(p["title"] == backend.DIFF_LABEL for p in panes()))
                    diff = backend.pane_id(next(p for p in panes() if p["title"] == backend.DIFF_LABEL))
                    wait(lambda: "No changes" in screen(diff))  # Yazi still selects b-clean.txt.
                    self.assertEqual(backend.review_file(editor, [str(root / "a-change.txt")], mode="diff"), diff)
                    wait(lambda: "MODIFIED" in screen(diff))
                    self.assertNotIn("UNSAVED_MODIFIED", screen(diff))
                    current_diff = next(p for p in panes() if backend.pane_id(p) == diff)
                    self.assertTrue(current_diff["is_floating"])
                    self.assertFalse(current_diff["is_fullscreen"])
                    self.assertGreater(current_diff["pane_columns"], 115)
                    self.assertGreater(current_diff["pane_rows"], 30)
                    # Upgrade an existing tiled/maximized diff without losing its pane.
                    backend.zellij("toggle-pane-embed-or-floating", "--pane-id", diff)
                    backend.zellij("toggle-fullscreen", "--pane-id", diff)
                    self.assertEqual(backend.review_file(editor, [str(root / "a-change.txt")], mode="diff"), diff)
                    self.assertTrue(next(p for p in panes() if backend.pane_id(p) == diff)["is_floating"])
                    self.assertFalse(next(p for p in panes() if backend.pane_id(p) == diff)["is_fullscreen"])
                    backend.zellij("hide-floating-panes", "--tab-id", str(current_diff["tab_id"]))
                    self.assertEqual(backend.review_file(editor, [str(root / "a-change.txt")], mode="diff"), diff)
                    wait(lambda: next(p for p in panes() if backend.pane_id(p) == diff)["is_focused"])
                    keys(diff, "q")
                    wait(lambda: len(panes()) == 2)
                    keys(files, "g", "l")
                    lazygit = wait(lambda: next((p for p in panes() if p["title"] == backend.LAZYGIT_LABEL), None))
                    git_tool = backend.pane_id(lazygit)
                    self.assertTrue(lazygit["is_floating"])
                    self.assertFalse(lazygit["is_fullscreen"])
                    wait(lambda: "a-change.txt" in screen(git_tool))
                    backend.zellij("hide-floating-panes", "--tab-id", str(lazygit["tab_id"]))
                    keys(files, "g", "l")
                    wait(lambda: next(p for p in panes() if backend.pane_id(p) == git_tool)["is_focused"])
                    self.assertEqual(len(panes()), 3)
                    keys(git_tool, "q")
                    wait(lambda: len(panes()) == 2)
                    # Agent mode uses an idle local process; no Codex model requests.
                    idle = [sys.executable, "-u", "-c", "import os,time; print('AGENT_HOME='+os.environ['CODEX_HOME']); time.sleep(600)"]
                    homes = root / "homes"
                    (homes / ".codex").mkdir(parents=True)
                    (homes / ".codex-personal").mkdir()
                    with patch.object(backend, "codex_command", return_value=idle), \
                         patch.object(Path, "home", return_value=homes):
                        created = backend.launch(root, session, profile="personal")
                    tab = int(created["tab"])
                    wait(lambda: len([p for p in panes() if p["tab_id"] == tab]) == 2)
                    agent = backend.pane_id(next(p for p in panes() if p["tab_id"] == tab and p["title"] == "Codex"))
                    wait(lambda: str(homes / ".codex-personal") in screen(agent))
                    with patch.dict(os.environ, {"ZELLIJ_HELIX_EDITOR": "0"}):
                        tool = backend.review_file(agent, [str(root / "a-change.txt")])
                        wait(lambda: "MODIFIED" in screen(tool))
                        self.assertNotEqual(tool, editor)
                        keys(tool, "i")
                        backend.zellij("paste", "--pane-id", tool, "AGENT_UNSAVED_")
                        keys(tool, "Esc")
                        self.assertEqual(backend.review_file(agent, [str(root / "b-clean.txt")]), tool)
                        wait(lambda: "CLEAN" in screen(tool))
                        self.assertEqual(backend.review_file(agent, [str(root / "a-change.txt")]), tool)
                        wait(lambda: "AGENT_UNSAVED_MODIFIED" in screen(tool))
                        self.assertTrue(next(p for p in panes() if backend.pane_id(p) == tool)["is_fullscreen"])
                        self.assertEqual(len([p for p in panes() if p["tab_id"] == tab]), 3)
                        with patch.object(backend, "codex_command", return_value=idle):
                            another = backend.launch(root, session)
                        another_tab = int(another["tab"])
                        wait(lambda: any(p["tab_id"] == another_tab and p["title"] == "Codex" for p in panes()))
                        another_agent = backend.pane_id(next(p for p in panes() if p["tab_id"] == another_tab and p["title"] == "Codex"))
                        another_tool = backend.review_file(another_agent, [str(root / "b-clean.txt")])
                        wait(lambda: "CLEAN" in screen(another_tool))
                        self.assertNotEqual(another_tool, tool)
                        self.assertEqual(backend.review_file(agent, [str(root / "a-change.txt")]), tool)
                        self.assertIn("AGENT_UNSAVED_MODIFIED", screen(tool))
                        self.assertEqual(next(p for p in panes() if backend.pane_id(p) == another_tool)["tab_id"], another_tab)
                    self.assertIn("SPECIAL_FILE", screen(editor))
                    check_git_changes(self, root, files, panes, screen, keys, wait)
            finally:
                subprocess.run(["zellij", "kill-session", session], capture_output=True, timeout=10)
                subprocess.run(["zellij", "delete-session", session], capture_output=True, timeout=10)
                os.close(master)
                reader.join(timeout=2)
                os.waitpid(pid, 0)
