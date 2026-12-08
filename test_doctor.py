import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import zellij_helix as app


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        (self.home / ".codex").mkdir()
        (self.home / ".codex-personal").mkdir()
        self.versions = {"zellij": "zellij 0.46.1", "yazi": "Yazi\nVersion: 26.9.1",
                         "git": "git version 2.55.0", "codex": "codex-cli 0.174.0",
                         "hx": "helix 25.07.1", "less": "less 704", "lazygit": "version=0.65.1"}

    def diagnose(self, *, missing=(), failures=None, environment=None, directory=None, **kwargs):
        failures = failures or {}
        commands = []
        def run(command, **options):
            commands.append(command)
            self.assertEqual(options["timeout"], 5)
            name = Path(command[0]).name
            if command[1:] == ["setup", "--check"]:
                return subprocess.CompletedProcess(command, 0, stdout='[LOOKING FOR CONFIG FILE FROM]: "' +
                                                   str(self.home / "zellij/config.kdl") + '"\n', stderr="")
            self.assertEqual(command[1:], ["--version"])
            if name in failures:
                failure = failures[name]
                if isinstance(failure, Exception):
                    raise failure
                return subprocess.CompletedProcess(command, 1, stdout="", stderr=failure)
            return subprocess.CompletedProcess(command, 0, stdout=self.versions[name], stderr="")
        output = io.StringIO()
        with patch.dict(os.environ, environment or {}, clear=True), \
             patch.object(Path, "home", return_value=self.home), \
             patch.object(app.shutil, "which", side_effect=lambda name: None if name in missing else "/tools/" + name), \
             patch.object(app.subprocess, "run", side_effect=run), \
             patch.object(app, "zellij", side_effect=AssertionError("Doctor must not send session actions")), \
             contextlib.redirect_stdout(output):
            code = app.doctor(directory or app.ROOT, **kwargs)
        return code, output.getvalue(), commands

    def test_healthy_environment_reports_versions_paths_and_no_session_actions(self):
        code, report, _ = self.diagnose()
        self.assertEqual(code, 0)
        for expected in ("0.46.1", "26.9.1", "0.174.0", str(app.ROOT / "yazi"),
                         str(self.home / ".codex"), str(self.home / "zellij/config.kdl")):
            self.assertIn(expected, report)
        self.assertNotIn("[ERROR]", report)

    def test_missing_required_tools_are_all_reported(self):
        code, report, _ = self.diagnose(missing=("zellij", "yazi", "codex"))
        self.assertEqual(code, 1)
        for name in ("zellij", "yazi", "codex"):
            self.assertRegex(report, r"\[ERROR\].*" + name)

    def test_optional_tools_only_warn_in_agent_mode(self):
        code, report, _ = self.diagnose(missing=("hx", "less", "lazygit"))
        self.assertEqual(code, 0)
        for name in ("hx", "less", "lazygit"):
            self.assertRegex(report, r"\[WARN\].*" + name)

    def test_editor_mode_requires_helix_but_not_codex(self):
        code, report, _ = self.diagnose(missing=("codex",), editor=True)
        self.assertEqual(code, 0)
        self.assertNotIn("Codex home", report)
        code, report, _ = self.diagnose(missing=("hx",), editor=True)
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*hx")

    def test_old_zellij_is_an_error_and_untested_yazi_warns(self):
        self.versions.update(zellij="zellij 0.45.0", yazi="Yazi 27.1.0")
        code, report, _ = self.diagnose()
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*zellij.*0\.46\.1")
        self.assertRegex(report, r"\[WARN\].*yazi.*26\.9\.1")

    def test_timeouts_and_failed_probes_do_not_abort_remaining_checks(self):
        code, report, commands = self.diagnose(failures={
            "zellij": subprocess.TimeoutExpired(["zellij", "--version"], 5),
            "lazygit": "cannot start"})
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*zellij.*timed out")
        self.assertRegex(report, r"\[WARN\].*lazygit.*cannot start")
        self.assertIn(["/tools/git", "--version"], commands)

    def test_selected_profile_matches_launch_precedence(self):
        code, report, _ = self.diagnose(session="work", profile="personal")
        self.assertEqual(code, 0)
        self.assertIn(str(self.home / ".codex-personal"), report)
        (self.home / ".codex-personal").rmdir()
        code, report, _ = self.diagnose(profile="personal")
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*Codex home.*does not exist")

    def test_codex_home_environment_and_session_precedence(self):
        custom = self.home / "custom"
        custom.mkdir()
        environment = {"CODEX_HOME": str(custom)}
        code, report, _ = self.diagnose(environment=environment)
        self.assertEqual(code, 0)
        self.assertIn(f"Codex home (CODEX_HOME): {custom}", report)
        code, report, _ = self.diagnose(environment=environment, session="work")
        self.assertEqual(code, 0)
        self.assertIn(f"Codex home (work): {self.home / '.codex'}", report)

    def test_missing_default_home_warns_but_explicit_profile_must_exist(self):
        (self.home / ".codex").rmdir()
        code, report, _ = self.diagnose()
        self.assertEqual(code, 0)
        self.assertRegex(report, r"\[WARN\].*Codex home.*missing")
        code, report, _ = self.diagnose(profile="work")
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*Codex home")

    def test_missing_project_and_bundled_configuration_are_errors(self):
        code, report, _ = self.diagnose(directory=self.home / "missing")
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*Project directory")
        with patch.object(app, "ROOT", self.home):
            code, report, _ = self.diagnose()
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*Bundled Yazi config.*keymap.toml")

    def test_codex_home_pointing_to_a_file_is_a_blocking_error(self):
        invalid = self.home / "not-a-directory"
        invalid.write_text("placeholder", encoding="utf-8")
        code, report, _ = self.diagnose(environment={"CODEX_HOME": str(invalid)})
        self.assertEqual(code, 1)
        self.assertRegex(report, r"\[ERROR\].*Codex home.*not a directory")

    def test_unrecognized_required_tool_version_is_an_error(self):
        for name in ("git", "codex", "hx"):
            with self.subTest(tool=name):
                original = self.versions[name]
                self.versions[name] = "unrecognized argument --version"
                code, report, _ = self.diagnose(editor=name == "hx")
                self.versions[name] = original
                self.assertEqual(code, 1)
                self.assertRegex(report, r"\[ERROR\].*" + name + ".*version")

    def test_doctor_cli_does_not_launch_a_workspace(self):
        with patch("sys.argv", ["zellij-helix", "doctor", ".", "--profile", "personal"]), \
             patch.object(app, "doctor", return_value=1) as diagnose, \
             patch.object(app, "launch", side_effect=AssertionError("Must not launch")):
            self.assertEqual(app.main(), 1)
            diagnose.assert_called_once_with(".", session=None, editor=False, profile="personal")

    def test_a_project_named_doctor_can_still_be_launched_explicitly(self):
        with patch("sys.argv", ["zellij-helix", "./doctor"]), \
             patch.object(app, "launch", return_value={}) as launch, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(app.main(), 0)
            launch.assert_called_once_with("./doctor", None, editor=False, profile=None)
