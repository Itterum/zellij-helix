import tempfile
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import zellij_helix as backend
from zellij.install_plugins import with_bindings, with_tab_template


class PluginLayoutTests(unittest.TestCase):
    def test_selected_session_ignores_inherited_native_session_id(self):
        with patch.dict(os.environ, {"ZELLIJ_SESSION_ID": "another-session"}), \
             patch.object(backend.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run:
            backend.zellij("list-panes", session="chosen")
            self.assertNotIn("ZELLIJ_SESSION_ID", run.call_args.kwargs["env"])
            self.assertIn("chosen", run.call_args.args[0])

    def test_install_bindings_is_idempotent_and_follows_existing_overrides(self):
        original = 'keybinds preset="default" {\n session { bind "h" { Run "}"; } }\n // } ignored\n}\n'
        block = '\n    // BEGIN zellij-helix plugins\n    session { bind "h" { SwitchToMode "Normal"; } }\n    // END zellij-helix plugins\n'
        configured = with_bindings(original, block)
        self.assertEqual(with_bindings(configured, block), configured)
        self.assertLess(configured.index('Run "}"'), configured.index('// BEGIN'))
        self.assertTrue(configured.endswith(block + '}\n'))

    def test_tab_template_contains_all_three_workspace_plugins_and_shell(self):
        configured = with_tab_template("keybinds {}\n", 'layout {\n pane command="shell"\n pane plugin location="status"\n }')
        self.assertIn('tab_template {', configured)
        self.assertIn('command="shell"', configured)
        self.assertIn('pane plugin location="status"', configured)

    def test_plugins_are_optional_and_surround_workspace_when_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            plugins = Path(directory)
            with patch.object(backend, "PLUGIN_DIR", plugins), \
                 patch.object(backend.shutil, "which", return_value="tool"):
                plain = backend.layout(directory, editor=True)
                self.assertNotIn('name="Sessions"', plain)
                for name in ("session-sidebar", "zjstatus"):
                    (plugins / (name + ".wasm")).touch()
                enhanced = backend.layout(directory, editor=True)
                self.assertLess(enhanced.index('name="Sessions"'), enhanced.index('name="Helix"'))
                self.assertLess(enhanced.index('name="Helix"'), enhanced.index('name="Files"'))
                self.assertIn('plugin location="status-bar"', enhanced)
                self.assertIn('plugin location="tab-bar"', enhanced)
                self.assertIn('focus=true', enhanced)


if __name__ == "__main__":
    unittest.main()
