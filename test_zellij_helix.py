import contextlib
import io
import os
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import zellij_helix as backend


def pane(number, tab, title, fullscreen=False, floating=False):
    return {"id": number, "tab_id": tab, "title": title, "is_plugin": False,
            "exited": False, "is_fullscreen": fullscreen, "is_floating": floating,
            "pane_cwd": str(backend.ROOT)}


class ZellijTests(unittest.TestCase):
    def test_saved_session_does_not_count_as_a_running_server(self):
        dead = subprocess.CompletedProcess([], 1, stdout="", stderr="There is no active session!")
        saved = subprocess.CompletedProcess([], 0, stdout="saved\n", stderr="")
        done = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(backend.shutil, "which", return_value="zellij"), \
             patch.object(backend, "layout", return_value="layout {}"), \
             patch.object(backend.subprocess, "run", side_effect=[dead, saved, done, done]) as run, \
             patch.object(backend, "zellij") as action:
            backend.launch(backend.ROOT, "saved", editor=True)
            self.assertEqual(run.call_args_list[0].args[0][1:4], ["--session", "saved", "action"])
            self.assertEqual(run.call_args_list[2].args[0], ["zellij", "attach", "--create-background", "saved"])
            action.assert_called_once_with("new-tab", "--layout-string", "layout {}", session="saved")

    def test_primary_resurrection_keeps_the_new_entrypoint_and_profile(self):
        with patch("sys.argv", ["zellij_helix.py", "primary", "--codex-home", "personal-home", ".", "--", "hx"]), \
             patch.dict(os.environ, {"ZELLIJ_SESSION_NAME": "test", "ZELLIJ_PANE_ID": "0"}), \
             patch.object(backend, "zellij") as action, \
             patch.object(backend.os, "name", "nt"), \
             patch.object(backend.os, "chdir"), \
             patch.object(backend.subprocess, "call", return_value=0):
            with self.assertRaises(SystemExit):
                backend.run_pane()
            self.assertEqual(action.call_args.args[:3], ("set-resurrect-command", "--pane-id", "0"))
            self.assertIn(str(backend.ROOT / "zellij_helix.py"), action.call_args.args)
            self.assertIn("--internal-pane", action.call_args.args)
            self.assertIn("personal-home", action.call_args.args)

    def test_files_wrapper_finds_primary_after_restoring_extra_panes(self):
        panes = [pane(0, 1, "Codex"), pane(1, 1, "Files"), pane(2, 1, "Terminal")]
        panes[0]["terminal_command"] = "python zellij_helix.py --internal-pane primary . -- codex"
        with patch("sys.argv", ["zellij_helix.py", "files", "--yazi", "yazi", "."]), \
             patch.object(backend, "zellij", return_value=panes), \
             patch.dict(os.environ, {"ZELLIJ_PANE_ID": "1"}), \
             patch.object(backend.time, "monotonic", side_effect=[0, 11]), \
             patch.object(backend.os, "name", "nt"), \
             patch.object(backend.os, "chdir"), \
             patch.object(backend.subprocess, "call", return_value=42):
            with self.assertRaises(SystemExit) as stopped:
                backend.run_pane()
            self.assertEqual(stopped.exception.code, 42)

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
             patch.object(backend, "zellij"), \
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

    def test_git_tools_open_centered_floating_panes(self):
        for mode, label, command in (("diff", "zellij-helix:diff", ["less", "snapshot.patch"]),
                                     ("lazygit", "zellij-helix:lazygit", ["lazygit"])):
            with self.subTest(mode=mode):
                calls = []
                panes = [pane(0, 1, "Helix")]
                def action(*args, **kwargs):
                    calls.append(args)
                    if args[0] == "list-panes":
                        return panes
                    if args[0] == "new-pane":
                        panes.append(pane(2, 1, label, floating=True))
                        return "terminal_2"
                    return ""
                with patch.object(backend, "zellij", side_effect=action), \
                     patch.object(backend, "diff_command", return_value=command), \
                     patch.object(backend.shutil, "which", return_value="lazygit"), \
                     patch.dict(os.environ, {"ZELLIJ_HELIX_EDITOR": "1"}):
                    self.assertEqual(backend.review_file("0", [str(backend.ROOT)], mode=mode), "terminal_2")
                create = next(c for c in calls if c[0] == "new-pane")
                for flag, value in (("--tab-id", "1"), ("--name", label), ("--x", "5%"),
                                    ("--y", "5%"), ("--width", "90%"), ("--height", "90%")):
                    self.assertEqual(create[create.index(flag) + 1], value)
                self.assertIn("--floating", create)
                self.assertIn("--close-on-exit", create)
                self.assertEqual(list(create[create.index("--") + 1:]), command)
                self.assertFalse(any(c[0] == "toggle-fullscreen" for c in calls))

    def test_git_tools_reuse_only_their_tab_and_refresh_diff(self):
        for mode, label in (("diff", "zellij-helix:diff"), ("lazygit", "zellij-helix:lazygit")):
            with self.subTest(mode=mode):
                panes = [pane(0, 1, "Codex"), pane(8, 2, label, floating=True),
                         pane(2, 1, label, floating=True)]
                with patch.object(backend, "zellij", return_value=panes) as action, \
                     patch.object(backend, "diff_command", return_value=["less", "snapshot.patch"]), \
                     patch.object(backend.shutil, "which", return_value="lazygit"):
                    self.assertEqual(backend.review_file("0", [str(backend.ROOT)], mode=mode), "terminal_2")
                calls = [c.args for c in action.call_args_list]
                self.assertIn(("focus-pane-id", "terminal_2"), calls)
                self.assertFalse(any(c[0] in ("new-pane", "toggle-fullscreen") for c in calls))
                self.assertEqual(any(c[0] == "send-keys" for c in calls), mode == "diff")

    def test_existing_maximized_diff_converts_to_floating(self):
        panes = [pane(0, 1, "Codex"), pane(2, 1, backend.DIFF_LABEL, fullscreen=True)]
        with patch.object(backend, "zellij", return_value=panes) as action, \
             patch.object(backend, "diff_command", return_value=["less", "snapshot.patch"]):
            self.assertEqual(backend.review_file("0", ["file.txt"], mode="diff"), "terminal_2")
        calls = [c.args for c in action.call_args_list]
        self.assertIn(("toggle-fullscreen", "--pane-id", "terminal_2"), calls)
        self.assertIn(("toggle-pane-embed-or-floating", "--pane-id", "terminal_2"), calls)
        self.assertFalse(any(c[0] == "new-pane" for c in calls))

    def test_missing_lazygit_does_not_create_a_pane(self):
        with patch.object(backend, "zellij", return_value=[pane(0, 1, "Codex")]) as action, \
             patch.object(backend.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "lazygit is not on PATH"):
                backend.review_file("0", [str(backend.ROOT)], mode="lazygit")
        self.assertFalse(any(c.args[0] == "new-pane" for c in action.call_args_list))

    def test_cli_routes_lazygit_from_yazi_without_launching_a_workspace(self):
        with patch("sys.argv", ["zellij-helix", "--lazygit", str(backend.ROOT)]), \
             patch.dict(os.environ, {"ZELLIJ_HELIX_ANCHOR": "terminal_7"}), \
             patch.object(backend, "review_file", return_value="terminal_9") as review, \
             patch.object(backend, "launch") as launch:
            self.assertEqual(backend.main(), 0)
            review.assert_called_once_with("terminal_7", [str(backend.ROOT)], mode="lazygit")
            launch.assert_not_called()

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
