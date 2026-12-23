"""Unit tests for git-drive-sync."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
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
    loader = importlib.machinery.SourceFileLoader("git_drive_sync", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


gds = load_module()


class TestCLIAndDependencies(unittest.TestCase):
    """Tests for CLI parsing, help/version without deps, and missing dependencies."""

    def test_version_works_without_git_or_rclone(self) -> None:
        env = os.environ.copy()
        env["PATH"] = ""
        res = subprocess.run(
            [os.sys.executable, str(SCRIPT_PATH), "--version"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("git-drive-sync 0.1.0", res.stdout)

    def test_help_works_without_git_or_rclone(self) -> None:
        env = os.environ.copy()
        env["PATH"] = ""
        res = subprocess.run(
            [os.sys.executable, str(SCRIPT_PATH), "--help"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("SOURCE", res.stdout)
        self.assertIn("DESTINATION", res.stdout)
        self.assertIn("--dry-run", res.stdout)
        self.assertNotIn("--yes", res.stdout)

    def test_parser_options(self) -> None:
        parser = gds.build_parser()
        args = parser.parse_args(["-n", "-v", ".", "gdrive:Projects/App"])
        self.assertTrue(args.dry_run)
        self.assertTrue(args.verbose)
        self.assertEqual(args.source, ".")
        self.assertEqual(args.destination, "gdrive:Projects/App")

    def test_missing_git(self) -> None:
        with mock.patch.object(gds.shutil, "which", side_effect=lambda name: None if name == "git" else "/usr/bin/rclone"):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.check_dependencies()
            self.assertEqual(ctx.exception.exit_code, gds.EXIT_MISSING_DEP)
            self.assertIn("git is not installed", str(ctx.exception))

    def test_missing_rclone(self) -> None:
        with mock.patch.object(gds.shutil, "which", side_effect=lambda name: "/usr/bin/git" if name == "git" else None):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.check_dependencies()
            self.assertEqual(ctx.exception.exit_code, gds.EXIT_MISSING_DEP)
            self.assertIn("sudo pacman -S rclone", str(ctx.exception))
            self.assertIn("https://rclone.org/install/", str(ctx.exception))


class TestDestinationValidation(unittest.TestCase):
    """Tests for destination parsing, root/overlap rejection, and remote checks."""

    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="gds-unit-dest-"))
        self.repo = self.tmpdir / "repo"
        self.repo.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reject_empty_and_control_chars(self) -> None:
        for bad in ("", "   ", "gdrive:a\nb", "gdrive:a\x00b", "gdrive:a\rb"):
            with self.subTest(bad=bad):
                with self.assertRaises(gds.SyncError):
                    gds.parse_destination(bad)

    def test_reject_connection_string(self) -> None:
        with self.assertRaises(gds.SyncError):
            gds.parse_destination(":local:/tmp/dest")

    def test_reject_remote_root_and_traversal(self) -> None:
        for bad in ("gdrive:", "gdrive:/", "gdrive:.", "gdrive:./", "gdrive:Projects/../Other"):
            with self.subTest(bad=bad):
                with self.assertRaises(gds.SyncError):
                    gds.parse_destination(bad)

    def test_reject_local_root_and_leading_dash(self) -> None:
        with self.assertRaises(gds.SyncError):
            gds.parse_destination("/")
        with self.assertRaises(gds.SyncError):
            gds.parse_destination("-weird")

    def test_reject_local_symlink_destination(self) -> None:
        target = self.tmpdir / "real_dest"
        target.mkdir()
        link = self.tmpdir / "link_dest"
        link.symlink_to(target)
        with self.assertRaises(gds.SyncError):
            gds.parse_destination(str(link))

    def test_reject_local_overlap(self) -> None:
        sub = self.repo / "sub"
        sub.mkdir()
        for bad in (self.repo, sub, self.tmpdir):
            with self.subTest(bad=bad):
                with self.assertRaises(gds.SyncError):
                    gds.validate_local_destination_overlap(self.repo, bad)

    def test_reject_unregistered_remote(self) -> None:
        dest = gds.parse_destination("gdrive:Projects/MyApp")
        with mock.patch.object(
            gds,
            "run_rclone",
            return_value=subprocess.CompletedProcess([], 0, stdout="other: s3\n", stderr=""),
        ):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.validate_destination("/usr/bin/rclone", self.repo, dest)
            self.assertIn("rclone config", str(ctx.exception))

    def test_reject_unsafe_remote_backend_types(self) -> None:
        for btype in ("local", "alias", "combine"):
            dest = gds.parse_destination("myrem:Projects/MyApp")
            with mock.patch.object(
                gds,
                "run_rclone",
                return_value=subprocess.CompletedProcess([], 0, stdout=f"myrem: {btype}\n", stderr=""),
            ):
                with self.subTest(btype=btype):
                    with self.assertRaises(gds.SyncError):
                        gds.validate_destination("/usr/bin/rclone", self.repo, dest)

    def test_reject_no_common_checksum(self) -> None:
        dest = gds.parse_destination("gdrive:Projects/MyApp")
        local_info = gds.BackendInfo("local", "/tmp", "local", frozenset({"md5", "sha1"}), False, False)
        remote_info = gds.BackendInfo("drive", "", "drive", frozenset({"crc32"}), False, True)
        with mock.patch.object(gds, "get_backend_info", return_value=local_info):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.verify_common_checksum("/usr/bin/rclone", self.repo, dest, remote_info)
            self.assertIn("No common verifiable checksum algorithm", str(ctx.exception))

    def test_remote_error_redacts_secrets(self) -> None:
        dest = gds.parse_destination("gdrive:Projects/MyApp")
        fake_res = subprocess.CompletedProcess(
            [],
            1,
            stdout="",
            stderr="permission denied\naccess_token=SUPERSECRET123\n",
        )
        with mock.patch.object(gds, "run_rclone", return_value=fake_res):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.check_remote_access("/usr/bin/rclone", dest)
            self.assertNotIn("SUPERSECRET123", str(ctx.exception))
            self.assertIn("[redacted line containing potential credential]", str(ctx.exception))


class TestSourceValidationAndPaths(unittest.TestCase):
    """Tests for source repo validation, special files, and NUL path handling."""

    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="gds-unit-src-"))
        self.git_bin = shutil.which("git")
        assert self.git_bin is not None

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _init_repo(self, path: Path, *, bare: bool = False) -> None:
        path.mkdir(parents=True, exist_ok=True)
        cmd = [self.git_bin, "init", "--bare" if bare else str(path)]
        if bare:
            cmd.append(str(path))
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_reject_nonexistent_and_non_git(self) -> None:
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(self.tmpdir / "missing"))
        plain = self.tmpdir / "plain"
        plain.mkdir()
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(plain))

    def test_reject_subdirectory_of_repo(self) -> None:
        repo = self.tmpdir / "repo"
        self._init_repo(repo)
        sub = repo / "subdir"
        sub.mkdir()
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(sub))

    def test_reject_bare_repo(self) -> None:
        bare = self.tmpdir / "bare.git"
        self._init_repo(bare, bare=True)
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(bare))

    def test_reject_alternates_and_lock_file(self) -> None:
        repo = self.tmpdir / "repo"
        self._init_repo(repo)
        alt = repo / ".git" / "objects" / "info" / "alternates"
        alt.parent.mkdir(parents=True, exist_ok=True)
        alt.write_text("/some/other/objects\n", encoding="utf-8")
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(repo))
        alt.unlink()

        lock = repo / ".git" / "index.lock"
        lock.write_text("", encoding="utf-8")
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(repo))

    def test_reject_symlink_source(self) -> None:
        repo = self.tmpdir / "repo"
        self._init_repo(repo)
        link = self.tmpdir / "repo_link"
        link.symlink_to(repo)
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(link))

    def test_reject_tracked_symlink_and_submodule(self) -> None:
        repo = self.tmpdir / "repo"
        self._init_repo(repo)
        (repo / "real.txt").write_text("hello", encoding="utf-8")
        (repo / "sym").symlink_to("real.txt")
        subprocess.run([self.git_bin, "-C", str(repo), "add", "real.txt", "sym"], check=True)
        with self.assertRaises(gds.SyncError):
            gds.check_staged_special_modes(self.git_bin, repo)

        repo2 = self.tmpdir / "repo2"
        self._init_repo(repo2)
        (repo2 / ".gitmodules").write_text("", encoding="utf-8")
        with self.assertRaises(gds.SyncError):
            gds.validate_source(self.git_bin, str(repo2))

    def test_parse_nul_paths_unicode_spaces_newlines(self) -> None:
        raw = b"a b.txt\x00\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e.txt\x00line1\nline2.txt\x00"
        parsed = gds.parse_nul_paths(raw)
        self.assertEqual(parsed, ["a b.txt", "日本語.txt", "line1\nline2.txt"])

    def test_reject_path_traversal(self) -> None:
        with self.assertRaises(gds.SyncError):
            gds.validate_relative_path("../escape.txt")
        with self.assertRaises(gds.SyncError):
            gds.validate_relative_path("/etc/passwd")


class TestConfirmationAndSafetyFlows(unittest.TestCase):
    """Tests for confirmation behavior, preview failure abort, and cleanup."""

    def test_confirm_sync_non_interactive_aborts(self) -> None:
        with mock.patch.object(gds.sys.stdin, "isatty", return_value=False):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.confirm_sync()
            self.assertEqual(ctx.exception.exit_code, gds.EXIT_CANCELLED)

    def test_confirm_sync_default_no_and_yes(self) -> None:
        with mock.patch.object(gds.sys.stdin, "isatty", return_value=True):
            with mock.patch("builtins.input", return_value=""):
                self.assertFalse(gds.confirm_sync())
            with mock.patch("builtins.input", return_value="n"):
                self.assertFalse(gds.confirm_sync())
            with mock.patch("builtins.input", return_value="y"):
                self.assertTrue(gds.confirm_sync())
            with mock.patch("builtins.input", return_value="YES"):
                self.assertTrue(gds.confirm_sync())

    def test_preview_failure_does_not_call_sync(self) -> None:
        dest = gds.Destination(raw="/tmp/fake-dest", is_remote=False, local_path=Path("/tmp/fake-dest"))
        fail_res = subprocess.CompletedProcess([], 1, stdout="", stderr="preview boom")
        with mock.patch.object(gds, "run_rclone", return_value=fail_res):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.run_rclone_preview("/usr/bin/rclone", Path("/tmp/snap"), dest, verbose=False)
            self.assertEqual(ctx.exception.exit_code, gds.EXIT_SYNC_ERROR)

    def test_run_cli_cancel_cleans_up_snapshot(self) -> None:
        tmpdir = Path(tempfile.mkdtemp(prefix="gds-unit-flow-"))
        try:
            repo = tmpdir / "repo"
            dest = tmpdir / "dest"
            repo.mkdir()
            dest.mkdir()
            git_bin = shutil.which("git")
            assert git_bin is not None
            subprocess.run([git_bin, "init", str(repo)], check=True, stdout=subprocess.DEVNULL)
            (repo / "a.txt").write_text("hello\n", encoding="utf-8")

            created_snaps: list[Path] = []
            real_mkdtemp = tempfile.mkdtemp

            def track_mkdtemp(*args: object, **kwargs: object) -> str:
                p = real_mkdtemp(*args, **kwargs)
                created_snaps.append(Path(p))
                return p

            with (
                mock.patch.object(gds.tempfile, "mkdtemp", side_effect=track_mkdtemp),
                mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
                mock.patch("builtins.input", return_value="n"),
                mock.patch("sys.stdout", new_callable=io.StringIO),
            ):
                rc = gds.run_cli([str(repo), str(dest)])

            self.assertEqual(rc, gds.EXIT_CANCELLED)
            self.assertTrue(created_snaps)
            for snap in created_snaps:
                self.assertFalse(snap.exists())
            self.assertEqual(list(dest.iterdir()), [])
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_preview_json_parsing_with_existing_dest_files(self) -> None:
        dest = gds.Destination(raw="/tmp/fake-dest", is_remote=False, local_path=Path("/tmp/fake-dest"))
        logs = "\n".join(
            [
                json.dumps({"msg": "Skipped copy as --dry-run is set (size 5)", "object": "new.txt"}),
                json.dumps({"msg": "Skipped copy as --dry-run is set (size 5)", "object": "mod.txt"}),
                json.dumps({"msg": "Skipped delete as --dry-run is set", "object": "old.txt"}),
            ]
        )
        preview_res = subprocess.CompletedProcess([], 0, stdout="", stderr=logs)
        with (
            mock.patch.object(gds, "run_rclone", return_value=preview_res),
            mock.patch.object(gds, "list_destination_files", return_value={"mod.txt", "old.txt"}),
        ):
            preview = gds.run_rclone_preview("/usr/bin/rclone", Path("/tmp/snap"), dest, verbose=False)
        self.assertTrue(preview.parsed)
        self.assertEqual(preview.new_files, 1)
        self.assertEqual(preview.updated_files, 1)
        self.assertEqual(preview.deleted_files, 1)
        self.assertEqual(preview.deleted_paths, ["old.txt"])


if __name__ == "__main__":
    unittest.main()
