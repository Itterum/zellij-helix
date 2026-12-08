import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import zellij_helix as backend


def pane(number, tab, title, fullscreen=False):
    return {"id": number, "tab_id": tab, "title": title, "is_plugin": False,
            "exited": False, "is_fullscreen": fullscreen, "pane_cwd": str(backend.ROOT)}


class ZellijTests(unittest.TestCase):
    def test_files_wrapper_can_rebind_to_existing_anchor_with_extra_panes(self):
        panes = [pane(0, 1, "Codex"), pane(1, 1, "Files"), pane(2, 1, "Terminal")]
        with patch("sys.argv", ["zellij_helix.py", "files", "--anchor", "terminal_0", "--yazi", "yazi", "."]), \
             patch.object(backend, "zellij", return_value=panes), \
             patch.dict(os.environ, {"ZELLIJ_PANE_ID": "1"}), \
             patch.object(backend.os, "name", "nt"), \
             patch.object(backend.os, "chdir"), \
             patch.object(backend.subprocess, "call", return_value=42) as child:
            with self.assertRaises(SystemExit) as stopped:
                backend.run_pane()
            self.assertEqual(stopped.exception.code, 42)
            self.assertEqual(child.call_args.kwargs["env"]["ZELLIJ_HELIX_ANCHOR"], "terminal_0")

    def test_windows_wrapper_waits_for_child_instead_of_detaching_pane(self):
        with patch("sys.argv", ["zellij_helix.py", "primary", ".", "--", "hx"]), \
             patch.object(backend.os, "name", "nt"), \
             patch.object(backend.os, "chdir"), \
             patch.object(backend.os, "execvpe", side_effect=AssertionError("Windows exec detaches the child")), \
             patch.object(backend.subprocess, "call", return_value=42) as child:
            with self.assertRaises(SystemExit) as stopped:
                backend.run_pane()
            self.assertEqual(stopped.exception.code, 42)
            self.assertEqual(child.call_args.args[0], ["hx"])

    def test_editor_reuses_anchor_without_fullscreen_or_new_pane(self):
        with patch.object(backend, "zellij", return_value=[pane(0, 1, "Helix")]) as call, \
             patch.object(backend, "open_files") as opened, \
             patch.dict(os.environ, {"ZELLIJ_HELIX_EDITOR": "1"}):
            self.assertEqual(backend.review_file("0", ["file.txt"]), "terminal_0")
            opened.assert_called_once_with("terminal_0", ["file.txt"])
            self.assertFalse(any(args[0] in ("new-pane", "toggle-fullscreen") for args, _ in call.call_args_list))

    def test_agent_reuses_only_editor_in_anchor_tab_and_keeps_fullscreen(self):
        panes = [pane(0, 1, "Codex"), pane(2, 1, backend.EDITOR_LABEL, True),
                 pane(8, 2, backend.EDITOR_LABEL)]
        with patch.object(backend, "zellij", return_value=panes) as call, \
             patch.object(backend, "open_files") as opened, \
             patch.dict(os.environ, {"ZELLIJ_HELIX_EDITOR": "0"}):
            self.assertEqual(backend.review_file("0", ["file.txt"]), "terminal_2")
            opened.assert_called_once_with("terminal_2", ["file.txt"])
            self.assertFalse(any(args[0] in ("new-pane", "toggle-fullscreen") for args, _ in call.call_args_list))

    def test_profile_name_and_explicit_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".codex").mkdir()
            (home / ".codex-personal").mkdir()
            with patch.object(Path, "home", return_value=home):
                self.assertEqual(backend.selected_profile("personal", None), "personal")
                self.assertEqual(backend.selected_profile("work", "personal"), "personal")
                (home / ".codex-personal").rmdir()
                self.assertIsNone(backend.selected_profile("personal", None))
                with self.assertRaisesRegex(ValueError, "does not exist"):
                    backend.selected_profile("work", "personal")


    def test_cli_works_inside_zellij_without_backend_switch(self):
        with patch("sys.argv", ["zellij-helix", ".", "--editor"]), \
             patch.dict(os.environ, {"ZELLIJ": "0", "ZELLIJ_HELIX_BACKEND": ""}), \
             patch.object(backend, "launch", return_value={"session": "test"}) as launch, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(backend.main(), 0)
            launch.assert_called_once()

    def test_cli_launches_without_backend_switch(self):
        with patch("sys.argv", ["zellij-helix", ".", "--session", "work", "--profile", "personal"]), \
             patch.object(backend, "launch", return_value={"session": "work"}) as launch, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(backend.main(), 0)
            launch.assert_called_once_with(".", "work", editor=False, profile="personal")
