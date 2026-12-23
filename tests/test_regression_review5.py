#!/usr/bin/env python3
"""Regression tests for Round 5 review findings (BUG-019 through BUG-021)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = Path(os.environ.get("GDS_SCRIPT_PATH", str(REPO_ROOT / "git-drive-sync")))


def load_module(script_path: Path):
    loader = importlib.machinery.SourceFileLoader("git_drive_sync_r5", str(script_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = mod
    loader.exec_module(mod)
    return mod


def run_cmd(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )


def init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    run_cmd(["git", "init", "-q"], cwd=repo)
    run_cmd(["git", "config", "user.name", "Test User"], cwd=repo)
    run_cmd(["git", "config", "user.email", "test@example.com"], cwd=repo)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    (repo / ".gitignore").write_text("ignored.tmp\nignored-dir/\n", encoding="utf-8")
    run_cmd(["git", "add", "README.md", ".gitignore"], cwd=repo)
    run_cmd(["git", "commit", "-q", "-m", "initial commit"], cwd=repo)


class FakeTTY:
    def isatty(self) -> bool:
        return True


def run_cli_approved(
    mod,
    source: Path,
    dest: Path,
    *,
    dry_run: bool = False,
    env_overrides: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    argv = [str(source), str(dest)]
    if dry_run:
        argv.insert(0, "--dry-run")
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    env_ctx = mock.patch.dict(os.environ, env_overrides or {}, clear=False)
    with (
        env_ctx,
        mock.patch.object(mod.sys, "stdin", FakeTTY()),
        mock.patch("builtins.input", return_value="y"),
        redirect_stdout(out_buf),
        redirect_stderr(err_buf),
    ):
        rc = mod.run_cli(argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


class TestReview5Regressions(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module(SCRIPT_PATH)
        self.tmpdir_obj = tempfile.TemporaryDirectory(prefix="gds-r5-test-")
        self.base = Path(self.tmpdir_obj.name)
        self.isolated_conf = self.base / "empty_rclone.conf"
        self.isolated_conf.write_text("", encoding="utf-8")
        self.old_rclone_conf = os.environ.get("RCLONE_CONFIG")
        os.environ["RCLONE_CONFIG"] = str(self.isolated_conf)

    def tearDown(self) -> None:
        if self.old_rclone_conf is None:
            os.environ.pop("RCLONE_CONFIG", None)
        else:
            os.environ["RCLONE_CONFIG"] = self.old_rclone_conf
        self.tmpdir_obj.cleanup()

    def _require_non_root(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("Running as root (euid=0); chmod 000 permission tests are bypassed by root.")

    # ------------------------------------------------------------------
    # BUG-019: Unreadable .git / worktree directories must abort, never delete
    # ------------------------------------------------------------------
    def test_bug019a_unreadable_git_object_dir_aborts_and_preserves_dest(self) -> None:
        """BUG-019(a): chmod 000 on HEAD loose object fanout dir must abort and preserve dest Git integrity."""
        self._require_non_root()
        repo = self.base / "repo"
        dest = self.base / "dest"
        init_repo(repo)
        dest.mkdir()

        # Initial clean sync
        rc_init, _out, err = run_cli_approved(self.mod, repo, dest)
        self.assertEqual(rc_init, 0, f"Initial sync failed: {err}")

        head_sha = run_cmd(["git", "rev-parse", "HEAD"], cwd=repo).stdout.strip()
        obj_fanout_dir = repo / ".git" / "objects" / head_sha[:2]
        obj_file_dest = dest / ".git" / "objects" / head_sha[:2] / head_sha[2:]
        self.assertTrue(obj_fanout_dir.is_dir(), "Expected loose HEAD object fanout dir")
        self.assertTrue(obj_file_dest.is_file(), "Expected synced HEAD object in dest")

        orig_mode = obj_fanout_dir.stat().st_mode & 0o777
        try:
            os.chmod(obj_fanout_dir, 0o000)
            rc_fail, out_fail, err_fail = run_cli_approved(self.mod, repo, dest)
            self.assertNotEqual(
                rc_fail,
                0,
                f"BUG-019(a): sync succeeded despite unreadable .git/objects/{head_sha[:2]}!\n"
                f"STDOUT:\n{out_fail}\nSTDERR:\n{err_fail}",
            )
            self.assertTrue(
                obj_file_dest.is_file(),
                "BUG-019(a): dest HEAD commit object was deleted!",
            )
            fsck = subprocess.run(
                ["git", "-C", str(dest), "fsck", "--full"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            self.assertEqual(
                fsck.returncode,
                0,
                f"BUG-019(a): dest repository corrupted (git fsck rc={fsck.returncode}): {fsck.stderr}",
            )
        finally:
            os.chmod(obj_fanout_dir, orig_mode)

        # After restoring permissions, sync must succeed again cleanly.
        (repo / "after_restore.txt").write_text("recovered\n", encoding="utf-8")
        rc_ok, _out, err_ok = run_cli_approved(self.mod, repo, dest)
        self.assertEqual(rc_ok, 0, f"Sync after permission restore failed: {err_ok}")
        self.assertEqual((dest / "after_restore.txt").read_text(encoding="utf-8"), "recovered\n")

    def test_bug019b_unreadable_untracked_dir_aborts_and_normal_delete_still_works(self) -> None:
        """BUG-019(b): chmod 000 on non-ignored untracked dir must abort and preserve dest file."""
        self._require_non_root()
        repo = self.base / "repo"
        dest = self.base / "dest"
        init_repo(repo)
        untracked_dir = repo / "untracked-dir"
        untracked_dir.mkdir()
        (untracked_dir / "keep.txt").write_text("important untracked data\n", encoding="utf-8")
        # Also include an ignored file to ensure normal gitignore behavior stays intact.
        (repo / "ignored.tmp").write_text("should be ignored\n", encoding="utf-8")
        dest.mkdir()

        rc_init, _out, err = run_cli_approved(self.mod, repo, dest)
        self.assertEqual(rc_init, 0, f"Initial sync failed: {err}")
        dest_keep = dest / "untracked-dir" / "keep.txt"
        self.assertEqual(dest_keep.read_text(encoding="utf-8"), "important untracked data\n")
        self.assertFalse((dest / "ignored.tmp").exists())

        orig_mode = untracked_dir.stat().st_mode & 0o777
        try:
            os.chmod(untracked_dir, 0o000)
            rc_fail, out_fail, err_fail = run_cli_approved(self.mod, repo, dest)
            self.assertNotEqual(
                rc_fail,
                0,
                f"BUG-019(b): sync succeeded despite unreadable untracked-dir!\n"
                f"STDOUT:\n{out_fail}\nSTDERR:\n{err_fail}",
            )
            self.assertTrue(
                dest_keep.is_file(),
                "BUG-019(b): dest/untracked-dir/keep.txt was deleted!",
            )
            self.assertEqual(dest_keep.read_text(encoding="utf-8"), "important untracked data\n")
        finally:
            os.chmod(untracked_dir, orig_mode)

        # After restoring permissions, normal sync works and real deletion mirrors deletion.
        (untracked_dir / "keep.txt").unlink()
        rc_del, _out, err_del = run_cli_approved(self.mod, repo, dest)
        self.assertEqual(rc_del, 0, f"Real deletion sync failed: {err_del}")
        self.assertFalse(dest_keep.exists(), "Real deletion should still mirror deletion to dest")

    def test_bug019c_unreadable_git_private_metadata_dir_aborts(self) -> None:
        """BUG-019(c): chmod 000 on arbitrary .git/private-metadata dir must abort and preserve dest."""
        self._require_non_root()
        repo = self.base / "repo"
        dest = self.base / "dest"
        init_repo(repo)
        priv_dir = repo / ".git" / "private-metadata"
        priv_dir.mkdir()
        (priv_dir / "keep.txt").write_text("meta\n", encoding="utf-8")
        dest.mkdir()

        rc_init, _out, err = run_cli_approved(self.mod, repo, dest)
        self.assertEqual(rc_init, 0, f"Initial sync failed: {err}")
        dest_meta = dest / ".git" / "private-metadata" / "keep.txt"
        self.assertTrue(dest_meta.is_file())

        orig_mode = priv_dir.stat().st_mode & 0o777
        try:
            os.chmod(priv_dir, 0o000)
            rc_fail, out_fail, err_fail = run_cli_approved(self.mod, repo, dest)
            self.assertNotEqual(
                rc_fail,
                0,
                f"BUG-019(c): sync succeeded despite unreadable .git/private-metadata!\n"
                f"STDOUT:\n{out_fail}\nSTDERR:\n{err_fail}",
            )
            self.assertTrue(dest_meta.is_file(), "BUG-019(c): dest/.git/private-metadata/keep.txt deleted!")
        finally:
            os.chmod(priv_dir, orig_mode)

    def test_bug019_unit_walk_onerror_and_git_stderr_rejected(self) -> None:
        """BUG-019 unit: os.walk onerror callback and git ls-files rc=0 stderr must raise SyncError."""
        repo = self.base / "unit_repo"
        init_repo(repo)

        # 1. Mock os.walk invoking its onerror callback
        def fake_walk(top, topdown=True, onerror=None, followlinks=False):
            if onerror is not None:
                onerror(PermissionError(13, "Permission denied", str(Path(top) / "objects" / "ab")))
            return iter([])

        with mock.patch.object(self.mod.os, "walk", side_effect=fake_walk):
            with self.assertRaises(self.mod.SyncError) as ctx:
                self.mod.collect_git_dir_files(repo)
            self.assertIn("Permission denied", str(ctx.exception))

        # 2. Mock git ls-files returning rc=0 with stderr warning (plus secret redaction check)
        fake_git = subprocess.CompletedProcess(
            args=["git"],
            returncode=0,
            stdout=b"README.md\x00",
            stderr=b"warning: could not open directory 'untracked-dir/': Permission denied\ntoken=SECRET999\n",
        )
        with mock.patch.object(self.mod, "run_git", return_value=fake_git):
            with self.assertRaises(self.mod.SyncError) as ctx:
                self.mod.collect_worktree_files("git", repo)
            msg = str(ctx.exception)
            self.assertIn("untracked-dir", msg)
            self.assertNotIn("SECRET999", msg)

    # ------------------------------------------------------------------
    # BUG-020: Local non-existent dest with non-existent RCLONE_CONFIG
    # ------------------------------------------------------------------
    def test_bug020_initial_local_sync_with_missing_rclone_config_and_missing_dest(self) -> None:
        """BUG-020: Missing RCLONE_CONFIG + missing local dest must work for dry-run and initial sync."""
        repo = self.base / "repo"
        init_repo(repo)
        missing_conf = self.base / "does_not_exist.conf"
        self.assertFalse(missing_conf.exists())
        dest = self.base / "brand_new_dest"
        self.assertFalse(dest.exists())

        env_override = {"RCLONE_CONFIG": str(missing_conf)}

        # 1. --dry-run must succeed and NOT create dest
        rc_dry, out_dry, err_dry = run_cli_approved(
            self.mod,
            repo,
            dest,
            dry_run=True,
            env_overrides=env_override,
        )
        self.assertEqual(
            rc_dry,
            0,
            f"BUG-020: dry-run failed with missing RCLONE_CONFIG + missing local dest!\n"
            f"STDOUT:\n{out_dry}\nSTDERR:\n{err_dry}",
        )
        self.assertFalse(dest.exists(), "BUG-020: --dry-run must NOT create missing local dest")

        # 2. Approved initial sync must succeed and create dest cleanly
        rc_sync, out_sync, err_sync = run_cli_approved(
            self.mod,
            repo,
            dest,
            dry_run=False,
            env_overrides=env_override,
        )
        self.assertEqual(
            rc_sync,
            0,
            f"BUG-020: initial sync failed with missing RCLONE_CONFIG + missing local dest!\n"
            f"STDOUT:\n{out_sync}\nSTDERR:\n{err_sync}",
        )
        self.assertTrue(dest.is_dir())
        self.assertEqual((dest / "README.md").read_text(encoding="utf-8"), "hello\n")
        fsck = subprocess.run(
            ["git", "-C", str(dest), "fsck", "--full"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(fsck.returncode, 0, f"Synced repo failed git fsck: {fsck.stderr}")

        # 3. Existing dest returning rc=3 from rclone lsjson must NEVER be treated as empty
        parsed_dest = self.mod.parse_destination(str(dest))
        fake_rc3 = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=3,
            stdout="",
            stderr="2026/12/23 00:00:00 Failed to lsjson: directory not found",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=fake_rc3):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects(
                    "rclone",
                    parsed_dest,
                    "md5",
                    require_hashes=True,
                    dest_exists=True,
                )

    # ------------------------------------------------------------------
    # BUG-021: Google Drive visibility flags, --drive-show-all-gdocs check,
    # and pre-created remote destination folder requirement
    # ------------------------------------------------------------------
    def test_bug021_drive_visibility_flags_and_rclone_support_check(self) -> None:
        """BUG-021: Drive flags must include auth-owner-only, starred-only, show-all-gdocs; unsupported rclone rejected."""
        remote_dest = self.mod.Destination(
            raw="gdrive:Projects/MyApp",
            is_remote=True,
            remote_name="gdrive",
            remote_path="Projects/MyApp",
        )
        flags = self.mod.rclone_drive_safety_flags(remote_dest)
        for required in (
            "--drive-auth-owner-only=false",
            "--drive-starred-only=false",
            "--drive-show-all-gdocs=true",
            "--drive-use-trash=true",
            "--drive-skip-shortcuts=false",
            "--drive-skip-dangling-shortcuts=false",
            "--drive-skip-gdocs=false",
            "--drive-trashed-only=false",
            "--drive-shared-with-me=false",
            "--drive-import-formats=",
            "--drive-allow-import-name-change=false",
        ):
            self.assertIn(required, flags, f"BUG-021: missing required Drive safety flag {required}")

        # Local destination must still get empty drive flags
        local_dest = self.mod.Destination(raw="/tmp/local", is_remote=False, local_path=Path("/tmp/local"))
        self.assertEqual(self.mod.rclone_drive_safety_flags(local_dest), [])

        self.assertTrue(
            hasattr(self.mod, "verify_rclone_drive_flag_support"),
            "BUG-021: verify_rclone_drive_flag_support helper missing",
        )

        # Older rclone help output missing --drive-show-all-gdocs must be rejected for Google Drive
        old_help = subprocess.CompletedProcess(
            args=["rclone", "help", "backend", "drive"],
            returncode=0,
            stdout=(
                "#### --drive-use-trash\n"
                "#### --drive-skip-shortcuts\n"
                "#### --drive-skip-dangling-shortcuts\n"
                "#### --drive-skip-gdocs\n"
                "#### --drive-trashed-only\n"
                "#### --drive-shared-with-me\n"
                "#### --drive-auth-owner-only\n"
                "#### --drive-starred-only\n"
                "#### --drive-import-formats\n"
                "#### --drive-allow-import-name-change\n"
            ),
            stderr="",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=old_help):
            with self.assertRaises(self.mod.SyncError) as ctx:
                self.mod.verify_rclone_drive_flag_support("rclone")
            self.assertIn("--drive-show-all-gdocs", str(ctx.exception))

        # Modern rclone help output containing all required flags must pass
        new_help = subprocess.CompletedProcess(
            args=["rclone", "help", "backend", "drive"],
            returncode=0,
            stdout=old_help.stdout + "#### --drive-show-all-gdocs\n",
            stderr="",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=new_help):
            self.mod.verify_rclone_drive_flag_support("rclone")

        # Real installed rclone (1.60.1-DEV in this sandbox) lacks --drive-show-all-gdocs
        real_rclone = shutil.which("rclone")
        if real_rclone:
            help_res = subprocess.run(
                [real_rclone, "help", "backend", "drive"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if "--drive-show-all-gdocs" not in help_res.stdout:
                with self.assertRaises(self.mod.SyncError):
                    self.mod.verify_rclone_drive_flag_support(real_rclone)

    def test_bug021_missing_drive_destination_folder_rejected(self) -> None:
        """BUG-021: Non-existent Google Drive destination (including first segment) must be rejected."""
        remote_dest = self.mod.Destination(
            raw="gdrive:NewTopFolder/MyApp",
            is_remote=True,
            remote_name="gdrive",
            remote_path="NewTopFolder/MyApp",
        )
        # Empty root listing -> first segment 'NewTopFolder' does not exist
        empty_root = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=0,
            stdout="[]",
            stderr="",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=empty_root):
            with self.assertRaises(self.mod.SyncError) as ctx:
                self.mod.inspect_drive_path_and_identity("rclone", remote_dest)
            msg = str(ctx.exception).lower()
            self.assertTrue(
                "pre-creat" in msg or "does not exist" in msg or "create" in msg,
                f"Expected clear message explaining pre-creation requirement, got: {ctx.exception}",
            )

        # First segment exists, second segment 'MyApp' does not exist -> must also be rejected
        root_with_parent = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=0,
            stdout=json.dumps([{"Name": "NewTopFolder", "Path": "NewTopFolder", "IsDir": True, "ID": "folderP1"}]),
            stderr="",
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            side_effect=[root_with_parent, empty_root],
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_drive_path_and_identity("rclone", remote_dest)

        # Both segments exist -> must succeed and return full non-empty ancestor chain with both IDs
        parent_with_target = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=0,
            stdout=json.dumps([{"Name": "MyApp", "Path": "MyApp", "IsDir": True, "ID": "folderT2"}]),
            stderr="",
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            side_effect=[root_with_parent, parent_with_target],
        ):
            chain, target_exists = self.mod.inspect_drive_path_and_identity("rclone", remote_dest)
            self.assertTrue(target_exists)
            self.assertEqual(
                chain,
                (("NewTopFolder", "folderP1"), ("NewTopFolder/MyApp", "folderT2")),
            )


if __name__ == "__main__":
    unittest.main()
