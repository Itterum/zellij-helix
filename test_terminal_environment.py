import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

import zellij_helix as app


class TerminalEnvironmentTests(unittest.TestCase):
    def test_interactive_environment_does_not_inherit_automation_color_settings(self):
        original = {"TERM": "dumb", "NO_COLOR": "1", "COLORTERM": "", "KEEP": "value"}
        with patch.dict(os.environ, original, clear=True):
            result = app.terminal_environment()
            self.assertEqual(dict(os.environ), original)
        self.assertEqual(result["TERM"], "xterm-256color")
        self.assertEqual(result["COLORTERM"], "truecolor")
        self.assertNotIn("NO_COLOR", result)
        self.assertEqual(result["KEEP"], "value")

    def test_existing_terminal_capabilities_are_preserved(self):
        with patch.dict(os.environ, {"TERM": "screen-256color", "COLORTERM": "24bit"}, clear=True):
            result = app.terminal_environment()
        self.assertEqual(result["TERM"], "screen-256color")
        self.assertEqual(result["COLORTERM"], "24bit")

    def test_new_session_receives_color_environment_without_changing_parent(self):
        done = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        inactive = subprocess.CompletedProcess([], 1, stdout="", stderr="inactive")
        with patch.dict(os.environ, {"TERM": "dumb", "NO_COLOR": "1"}, clear=True), \
             patch.object(app.shutil, "which", return_value="zellij"), \
             patch.object(app, "layout", return_value="layout {}"), \
             patch.object(app.subprocess, "run", side_effect=[inactive, done, done]) as run:
            app.launch(app.ROOT, session="colors", editor=True)
            self.assertEqual(os.environ["NO_COLOR"], "1")
        environment = run.call_args.kwargs["env"]
        self.assertEqual(environment["TERM"], "xterm-256color")
        self.assertNotIn("NO_COLOR", environment)


@unittest.skipUnless(shutil.which("pwsh"), "requires PowerShell for the optional shell hook")
class PowerShellColorsTests(unittest.TestCase):
    def run_hook(self, inside):
        hook = str(app.ROOT / "powershell/zellij-colors.ps1").replace("'", "''")
        command = (f". '{hook}'; "
                   "@{term=$env:TERM; no_color=$env:NO_COLOR; colorterm=$env:COLORTERM; "
                   "rendering=[string]$PSStyle.OutputRendering} | ConvertTo-Json -Compress")
        environment = {k: v for k, v in os.environ.items() if not k.startswith("ZELLIJ")}
        environment.update(TERM="dumb", NO_COLOR="1", COLORTERM="")
        if inside:
            environment["ZELLIJ_SESSION_NAME"] = "colors-test"
        result = subprocess.run([shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-Command", command],
                                env=environment, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_new_zellij_shell_enables_colors_before_starship(self):
        result = self.run_hook(True)
        self.assertEqual(result["term"], "xterm-256color")
        self.assertFalse(result["no_color"])
        self.assertEqual(result["colorterm"], "truecolor")
        self.assertEqual(result["rendering"], "Ansi")

    def test_non_zellij_shell_keeps_explicit_color_settings(self):
        result = self.run_hook(False)
        self.assertEqual(result["term"], "dumb")
        self.assertEqual(result["no_color"], "1")
