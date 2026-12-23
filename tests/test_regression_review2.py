"""Regression tests for Round 2 independent review findings (BUG-001 to BUG-006)."""

from __future__ import annotations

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

SCRIPT_PATH = Path(
    os.environ.get(
        "GDS_SCRIPT_PATH",
        str(Path(__file__).resolve().parent.parent / "git-drive-sync"),
    )
)


def load_module() -> types.ModuleType:
    """Load the extensionless git-drive-sync CLI script as a Python module."""
    loader = importlib.machinery.SourceFileLoader("git_drive_sync_reg2", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


gds = load_module()


class TestReview2Regressions(unittest.TestCase):
    """Regression tests reproducing BUG-001 through BUG-006."""

    def setUp(self) -> None:
        self.git_bin = shutil.which("git")
        self.rclone_bin = shutil.which("rclone")
        if self.git_bin is None or self.rclone_bin is None:
            self.skipTest("git and rclone are required for regression tests")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="gds-reg2-"))
        self.env = os.environ.copy()
        self.env["GIT_AUTHOR_NAME"] = "Test User"
        self.env["GIT_AUTHOR_EMAIL"] = "test@example.com"
        self.env["GIT_COMMITTER_NAME"] = "Test User"
        self.env["GIT_COMMITTER_EMAIL"] = "test@example.com"
        self.env["GIT_OPTIONAL_LOCKS"] = "0"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _git(self, repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.git_bin, "--no-optional-locks", *args],
            cwd=str(repo),
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )

    def _init_repo(self, repo: Path) -> None:
        repo.mkdir(parents=True, exist_ok=True)
        res = self._git(repo, ["init", "-b", "main"])
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_bug001_reject_union_backend(self) -> None:
        """BUG-001: union (and other wrapper/non-allowlisted) backends must be rejected."""
        repo = self.tmpdir / "repo"
        self._init_repo(repo)
        (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        (repo / "ignored.txt").write_text("DO NOT DELETE\n", encoding="utf-8")
        self._git(repo, ["add", ".gitignore"])
        self._git(repo, ["commit", "-m", "init"])

        parent = repo.parent
        dummy = self.tmpdir / "union_dummy"
        dummy.mkdir()
        rclone_conf = self.tmpdir / "rclone.conf"
        rclone_conf.write_text(
            f"[myunion]\ntype = union\nupstreams = {parent} {dummy}\n",
            encoding="utf-8",
        )
        run_env = self.env.copy()
        run_env["RCLONE_CONFIG"] = str(rclone_conf)

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, run_env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), "myunion:repo"])

        self.assertNotEqual(rc, 0, f"Expected union backend to be rejected, stdout={buf.getvalue()}")
        self.assertIn("not supported", err.getvalue())
        self.assertTrue((repo / "ignored.txt").exists(), "Source ignored.txt was deleted!")

    def test_bug002_reject_parent_directory_symlink(self) -> None:
        """BUG-002: tracked file whose parent directory becomes an external symlink must be rejected."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        outside = self.tmpdir / "outside"
        self._init_repo(repo)
        dest.mkdir()
        outside.mkdir()
        secret = outside / "secret"
        secret.write_text("FAKE-SECRET\n", encoding="utf-8")

        sub = repo / "dir"
        sub.mkdir()
        (sub / "secret").write_text("tracked\n", encoding="utf-8")
        self._git(repo, ["add", "dir/secret"])
        self._git(repo, ["commit", "-m", "add dir/secret"])

        # Replace dir with symlink to outside and ignore dir
        shutil.rmtree(sub)
        sub.symlink_to(outside)
        (repo / ".gitignore").write_text("dir\n", encoding="utf-8")

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), str(dest)])

        self.assertNotEqual(rc, 0, "Expected parent symlink directory to be rejected")
        self.assertFalse((dest / "dir" / "secret").exists(), "External file leaked to destination!")

    def test_bug003_reject_normalized_remote_root_variants(self) -> None:
        """BUG-003: remote:/./, remote:././, remote://. must be rejected as remote roots."""
        for bad in ("remote:/./", "remote:././", "remote://.", "remote:./", "remote:///"):
            with self.subTest(bad=bad):
                with self.assertRaises(gds.SyncError):
                    gds.parse_destination(bad)

    def test_bug004_pre_initial_commit_repo_stays_valid_git_repo(self) -> None:
        """BUG-004: git init repo (no commits yet) must remain a valid Git repo after sync."""
        repo = self.tmpdir / "fresh_repo"
        dest = self.tmpdir / "fresh_dest"
        self._init_repo(repo)
        dest.mkdir()

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), str(dest)])

        self.assertEqual(rc, 0, err.getvalue() + buf.getvalue())
        status_res = self._git(dest, ["status", "--porcelain"])
        self.assertEqual(status_res.returncode, 0, f"Destination not a valid Git repo: {status_res.stderr}")
        self.assertTrue((dest / ".git" / "objects").is_dir())
        self.assertTrue((dest / ".git" / "refs").is_dir())

    def test_bug005_reject_dangerous_rclone_env_vars(self) -> None:
        """BUG-005: RCLONE_IGNORE_EXISTING=true must not silently skip same-size repair."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        self._init_repo(repo)
        dest.mkdir()
        (repo / "file.txt").write_text("HELLO\n", encoding="utf-8")
        (dest / "file.txt").write_text("hello\n", encoding="utf-8")
        self._git(repo, ["add", "file.txt"])
        self._git(repo, ["commit", "-m", "init"])

        run_env = self.env.copy()
        run_env["RCLONE_IGNORE_EXISTING"] = "true"

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, run_env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), str(dest)])

        # Either rejected (rc != 0) OR repaired (HELLO\n). Fail closed is required by our fix.
        self.assertNotEqual(rc, 0, "Expected dangerous RCLONE_IGNORE_EXISTING env var to be rejected")
        self.assertEqual((dest / "file.txt").read_text(encoding="utf-8"), "hello\n")

    def test_bug006_detect_new_git_ref_during_snapshot(self) -> None:
        """BUG-006: new file added under .git/refs/heads during create_snapshot must abort."""
        repo = self.tmpdir / "repo"
        snap = self.tmpdir / "snap"
        self._init_repo(repo)
        snap.mkdir()
        (repo / "a.txt").write_text("hello\n", encoding="utf-8")
        self._git(repo, ["add", "a.txt"])
        self._git(repo, ["commit", "-m", "init"])

        wt_files, git_files = gds.collect_source_files(self.git_bin, repo)
        real_copy2 = shutil.copy2
        real_copyfileobj = shutil.copyfileobj
        injected = False

        def mutate_once() -> None:
            nonlocal injected
            if not injected:
                injected = True
                new_ref = repo / ".git" / "refs" / "heads" / "concurrent-branch"
                new_ref.parent.mkdir(parents=True, exist_ok=True)
                new_ref.write_text("0" * 40 + "\n", encoding="utf-8")

        def copy2_and_mutate(src: object, dst: object, *args: object, **kwargs: object) -> object:
            res = real_copy2(src, dst, *args, **kwargs)
            mutate_once()
            return res

        def copyfileobj_and_mutate(fsrc: object, fdst: object, *args: object, **kwargs: object) -> object:
            res = real_copyfileobj(fsrc, fdst, *args, **kwargs)
            mutate_once()
            return res

        with (
            mock.patch.object(gds.shutil, "copy2", side_effect=copy2_and_mutate),
            mock.patch.object(gds.shutil, "copyfileobj", side_effect=copyfileobj_and_mutate),
        ):
            with self.assertRaises(gds.SyncError):
                gds.create_snapshot(self.git_bin, repo, wt_files, git_files, snap)
        self.assertTrue(injected, "Mutation hook did not fire")

    def test_unknown_rclone_preview_log_does_not_fabricate_counts(self) -> None:
        """Section 3: unknown non-JSON log lines must not fabricate numeric counts."""
        dest = gds.Destination(raw="/tmp/fake-dest", is_remote=False, local_path=Path("/tmp/fake-dest"))
        fake_res = subprocess.CompletedProcess([], 0, stdout="", stderr="SOME UNKNOWN OUTPUT FORMAT\n")
        with mock.patch.object(gds, "run_rclone", return_value=fake_res):
            preview = gds.run_rclone_preview(self.rclone_bin, Path("/tmp/snap"), dest, verbose=False)
        self.assertFalse(preview.parsed)
        self.assertIsNone(preview.new_files)
        self.assertIn("SOME UNKNOWN OUTPUT FORMAT", preview.raw_lines)

    def test_cleanup_failure_not_reported_as_ok(self) -> None:
        """Section 3: snapshot cleanup failure must not print OK or return 0."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        self._init_repo(repo)
        dest.mkdir()
        (repo / "a.txt").write_text("hi\n", encoding="utf-8")

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.shutil, "rmtree", side_effect=OSError("boom")),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli(["--dry-run", str(repo), str(dest)])

        self.assertNotEqual(rc, 0)
        self.assertIn("Warning: Failed to clean up temporary snapshot", err.getvalue())


if __name__ == "__main__":
    unittest.main()
