"""Integration tests using real Git and real rclone in isolated temp directories."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "git-drive-sync"


def load_module() -> types.ModuleType:
    """Load the extensionless git-drive-sync CLI script as a Python module."""
    loader = importlib.machinery.SourceFileLoader("git_drive_sync_int", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


gds = load_module()


def tree_digest(root: Path) -> dict[str, str]:
    """Compute SHA-256 digests of every regular file under root."""
    digests: dict[str, str] = {}
    for cur, dirs, files in os.walk(root):
        dirs.sort()
        files.sort()
        for fname in files:
            fpath = Path(cur, fname)
            rel = fpath.relative_to(root).as_posix()
            digests[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
    return digests


class TestRealGitRcloneIntegration(unittest.TestCase):
    """End-to-end local integration tests with real git and real rclone."""

    def setUp(self) -> None:
        self.git_bin = shutil.which("git")
        self.rclone_bin = shutil.which("rclone")
        if self.git_bin is None or self.rclone_bin is None:
            self.skipTest("git and rclone are required for integration tests")

        self.tmpdir = Path(tempfile.mkdtemp(prefix="gds-int-"))
        self.repo = self.tmpdir / "repo"
        self.dest = self.tmpdir / "dest"
        self.global_cfg = self.tmpdir / "global.gitconfig"
        self.global_ignore = self.tmpdir / "global.gitignore"
        self.repo.mkdir()
        self.dest.mkdir()

        self.global_ignore.write_text("*.globalignored\n", encoding="utf-8")
        self.global_cfg.write_text(
            f"[core]\n\texcludesfile = {self.global_ignore}\n",
            encoding="utf-8",
        )

        self.env = os.environ.copy()
        self.env["GIT_CONFIG_GLOBAL"] = str(self.global_cfg)
        self.env["GIT_CONFIG_NOSYSTEM"] = "1"
        self.env["GIT_AUTHOR_NAME"] = "Test User"
        self.env["GIT_AUTHOR_EMAIL"] = "test@example.com"
        self.env["GIT_COMMITTER_NAME"] = "Test User"
        self.env["GIT_COMMITTER_EMAIL"] = "test@example.com"
        self.env["GIT_OPTIONAL_LOCKS"] = "0"

        self._git(["init", "-b", "main"])

        # Base commit files
        (self.repo / ".gitignore").write_text(
            "ignored_root.log\n*.buildcache\ntracked_but_ignored.txt\n",
            encoding="utf-8",
        )
        sub = self.repo / "sub"
        sub.mkdir()
        (sub / ".gitignore").write_text("nested_ignored.tmp\n", encoding="utf-8")
        (self.repo / "committed.txt").write_text("committed v1\n", encoding="utf-8")
        (self.repo / "unstaged.txt").write_text("base unstaged\n", encoding="utf-8")
        (self.repo / "staged_and_mod.txt").write_text("base both\n", encoding="utf-8")
        (self.repo / "deleted_tracked.txt").write_text("will be deleted\n", encoding="utf-8")
        (self.repo / "tracked_but_ignored.txt").write_text("still tracked\n", encoding="utf-8")
        (self.repo / "日本語 ファイル.txt").write_text("konnichiwa\n", encoding="utf-8")
        (self.repo / "line1\nline2.txt").write_text("newline name\n", encoding="utf-8")

        self._git(["add", "-f", "tracked_but_ignored.txt"])
        self._git(["add", "."])
        self._git(["commit", "-m", "initial commit"])

        # .git/info/exclude rule
        exclude_file = self.repo / ".git" / "info" / "exclude"
        exclude_file.write_text("info_excluded.dat\n", encoding="utf-8")

        # Working tree states after commit
        (self.repo / "unstaged.txt").write_text("modified unstaged\n", encoding="utf-8")
        (self.repo / "staged_only.txt").write_text("staged content\n", encoding="utf-8")
        self._git(["add", "staged_only.txt"])

        (self.repo / "staged_and_mod.txt").write_text("staged version\n", encoding="utf-8")
        self._git(["add", "staged_and_mod.txt"])
        (self.repo / "staged_and_mod.txt").write_text("working tree version\n", encoding="utf-8")

        (self.repo / "deleted_tracked.txt").unlink()
        (self.repo / "untracked.txt").write_text("hello untracked\n", encoding="utf-8")

        # Ignored untracked files (must NOT be synced)
        (self.repo / "ignored_root.log").write_text("ignore me\n", encoding="utf-8")
        (self.repo / "artifact.buildcache").write_text("cache\n", encoding="utf-8")
        (sub / "nested_ignored.tmp").write_text("nested ignore\n", encoding="utf-8")
        (self.repo / "info_excluded.dat").write_text("info exclude\n", encoding="utf-8")
        (self.repo / "secret.globalignored").write_text("global ignore\n", encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _git(self, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.git_bin, "--no-optional-locks", *args],
            cwd=str(cwd or self.repo),
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
        )

    def _run_sync(self, *, dry_run: bool = False, answer: str = "y") -> tuple[int, str]:
        argv = []
        if dry_run:
            argv.append("--dry-run")
        argv.extend([str(self.repo), str(self.dest)])
        buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value=answer),
            mock.patch("sys.stdout", buf),
        ):
            rc = gds.run_cli(argv)
        return rc, buf.getvalue()

    def test_dry_run_does_not_modify_destination(self) -> None:
        (self.dest / "preexisting.txt").write_text("keep during dry-run\n", encoding="utf-8")
        before_dest = tree_digest(self.dest)
        before_src = tree_digest(self.repo)

        rc, output = self._run_sync(dry_run=True)
        self.assertEqual(rc, 0, output)
        self.assertIn("Dry run completed", output)
        self.assertEqual(tree_digest(self.dest), before_dest)
        self.assertEqual(tree_digest(self.repo), before_src)

    def test_full_sync_mirror_and_repair(self) -> None:
        # Pre-seed destination with a previously synced ignored file and extra file
        (self.dest / "extra_only_dest.txt").write_text("remove me\n", encoding="utf-8")
        (self.dest / "ignored_root.log").write_text("stale ignored\n", encoding="utf-8")

        before_src = tree_digest(self.repo)
        rc, output = self._run_sync(dry_run=False, answer="y")
        self.assertEqual(rc, 0, output)
        self.assertIn("Synchronization completed successfully.", output)

        # Source must be completely unchanged
        self.assertEqual(tree_digest(self.repo), before_src)

        # Synced files present with exact contents
        self.assertEqual((self.dest / "committed.txt").read_text(encoding="utf-8"), "committed v1\n")
        self.assertEqual((self.dest / "unstaged.txt").read_text(encoding="utf-8"), "modified unstaged\n")
        self.assertEqual((self.dest / "staged_only.txt").read_text(encoding="utf-8"), "staged content\n")
        self.assertEqual((self.dest / "staged_and_mod.txt").read_text(encoding="utf-8"), "working tree version\n")
        self.assertEqual((self.dest / "untracked.txt").read_text(encoding="utf-8"), "hello untracked\n")
        self.assertEqual((self.dest / "tracked_but_ignored.txt").read_text(encoding="utf-8"), "still tracked\n")
        self.assertEqual((self.dest / "日本語 ファイル.txt").read_text(encoding="utf-8"), "konnichiwa\n")
        self.assertEqual((self.dest / "line1\nline2.txt").read_text(encoding="utf-8"), "newline name\n")
        self.assertFalse((self.dest / "deleted_tracked.txt").exists())

        # Ignored and extra files must NOT exist at destination
        for absent in (
            "ignored_root.log",
            "artifact.buildcache",
            "sub/nested_ignored.tmp",
            "info_excluded.dat",
            "secret.globalignored",
            "extra_only_dest.txt",
        ):
            self.assertFalse((self.dest / absent).exists(), f"{absent} should not exist at destination")

        # Verify Git state matches between source and destination
        for git_args in (
            ["status", "--porcelain"],
            ["log", "--oneline"],
            ["diff"],
            ["diff", "--staged"],
        ):
            src_out = self._git(git_args, cwd=self.repo).stdout
            dst_out = self._git(git_args, cwd=self.dest).stdout
            self.assertEqual(src_out, dst_out, f"Mismatch for git {' '.join(git_args)}")

        fsck_res = self._git(["fsck", "--full"], cwd=self.dest)
        self.assertEqual(fsck_res.returncode, 0)

        # Introduce missing, modified, SAME-SIZE modified, extra, and ignored files at dest
        (self.dest / "untracked.txt").unlink()
        (self.dest / "committed.txt").write_text("COMMITTED V1\n", encoding="utf-8")  # same byte length!
        (self.dest / "staged_only.txt").write_text("much longer corrupted content\n", encoding="utf-8")
        (self.dest / "rogue.txt").write_text("should be deleted\n", encoding="utf-8")
        (self.dest / "artifact.buildcache").write_text("stale cache\n", encoding="utf-8")

        rc2, output2 = self._run_sync(dry_run=False, answer="y")
        self.assertEqual(rc2, 0, output2)

        # Verify all corruptions were repaired, including same-size modification
        self.assertEqual((self.dest / "untracked.txt").read_text(encoding="utf-8"), "hello untracked\n")
        self.assertEqual((self.dest / "committed.txt").read_text(encoding="utf-8"), "committed v1\n")
        self.assertEqual((self.dest / "staged_only.txt").read_text(encoding="utf-8"), "staged content\n")
        self.assertFalse((self.dest / "rogue.txt").exists())
        self.assertFalse((self.dest / "artifact.buildcache").exists())

        # Source still immutable
        self.assertEqual(tree_digest(self.repo), before_src)

    def test_non_interactive_refuses_real_sync(self) -> None:
        buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=False),
            mock.patch("sys.stdout", buf),
        ):
            rc = gds.run_cli([str(self.repo), str(self.dest)])
        self.assertEqual(rc, gds.EXIT_CANCELLED)
        self.assertEqual(list(self.dest.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
