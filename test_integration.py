"""Real Zellij/Helix/Yazi checks in a Linux PTY; never use a user's session."""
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
from test_diff import fixture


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
                    self.assertTrue(next(p for p in panes() if backend.pane_id(p) == diff)["is_fullscreen"])
                    keys(diff, "q")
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
            finally:
                subprocess.run(["zellij", "kill-session", session], capture_output=True, timeout=10)
                subprocess.run(["zellij", "delete-session", session], capture_output=True, timeout=10)
                os.close(master)
                reader.join(timeout=2)
                os.waitpid(pid, 0)
