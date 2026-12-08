import re
from pathlib import Path
import subprocess
import tempfile
import unittest

import zellij_helix as app


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def fixture(root):
    git(root, "init", "-q")
    (root / "a-change.txt").write_text("ORIGINAL\n")
    (root / "b-clean.txt").write_text("CLEAN\n")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    (root / "a-change.txt").write_text("MODIFIED\n")


class DiffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="zellij helix test ", dir=app.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)

    def test_diff_includes_staged_and_unstaged_relative_to_head(self):
        git(self.root, "add", "a-change.txt")
        (self.root / "a-change.txt").write_text("LATEST\n")
        diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(self.root / "a-change.txt"))
        self.assertIn("-ORIGINAL", diff)
        self.assertIn("+LATEST", diff)

    def test_new_file_uses_literal_path_and_is_entirely_added(self):
        file = self.root / "new [1] it's %file.txt"
        file.write_text("NEW_FILE_CONTENT\n")
        diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(file))
        self.assertIn("+NEW_FILE_CONTENT", diff)

    def test_clean_file_has_clear_message(self):
        self.assertIn("No changes", app.git_diff(self.root / "b-clean.txt"))

    def test_deleted_file_diff_includes_removed_content_even_after_git_rm(self):
        for staged in (False, True):
            with self.subTest(staged=staged):
                path = self.root / "b-clean.txt"
                if not staged:
                    path.unlink()
                else:
                    git(self.root, "rm", "--", "b-clean.txt")
                diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(path))
                self.assertIn("deleted file mode", diff)
                self.assertIn("-CLEAN", diff)
                self.assertFalse(path.exists())

    def test_deleted_file_in_removed_directory_can_be_reviewed(self):
        directory = self.root / "removed folder"
        directory.mkdir()
        path = directory / "it's [1] файл.txt"
        path.write_text("REMOVED_NESTED_CONTENT\n", encoding="utf-8")
        git(self.root, "add", "--", str(path))
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "nested")
        path.unlink()
        directory.rmdir()
        diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(path))
        self.assertIn("-REMOVED_NESTED_CONTENT", diff)

    def test_unknown_missing_file_is_not_reported_as_clean(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            app.git_diff(self.root / "never existed.txt")

    def test_saved_addition_before_first_commit_is_shown_in_full(self):
        with tempfile.TemporaryDirectory(prefix="zellij helix test ", dir=app.ROOT) as folder:
            root = Path(folder)
            git(root, "init", "-q")
            path = root / "first файл.txt"
            path.write_text("FIRST_COMMIT_CONTENT\n", encoding="utf-8")
            git(root, "add", "--", str(path))
            diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(path))
            self.assertIn("+FIRST_COMMIT_CONTENT", diff)

    def test_non_repository_fails_without_opening_a_tool(self):
        with tempfile.TemporaryDirectory(prefix="zellij-nonrepo-") as folder:
            file = Path(folder) / "plain.txt"
            file.write_text("plain\n")
            with self.assertRaises(RuntimeError):
                app.git_diff(file)


class EditorCommandTests(unittest.TestCase):
    def test_windows_paths_are_literal_helix_arguments(self):
        self.assertEqual(
            app.open_command(["D:/test/a b.txt", "D:/тест/it's %sh{bad}.txt"]),
            ':open -- "D:/test/a b.txt" "D:/тест/it\'s %%sh{bad}.txt"',
        )

    def test_control_characters_are_rejected(self):
        with self.assertRaises(ValueError):
            app.open_command(["D:/bad\nname"])
