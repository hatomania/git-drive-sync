"""Regression tests for Round 4 independent review findings (BUG-013 through BUG-018 + Section 3)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from importlib.machinery import SourceFileLoader
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT_PATH = Path(
    os.environ.get(
        "GIT_DRIVE_SYNC_SCRIPT",
        str(Path(__file__).resolve().parent.parent / "git-drive-sync"),
    )
)


def load_module():
    """Load the target git-drive-sync script as a fresh Python module."""
    loader = SourceFileLoader("git_drive_sync_r4_test", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def init_repo(repo_dir: Path, *, commit: bool = True) -> None:
    """Create an isolated local Git repository."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo_dir), "config", "user.name", "Test User"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"],
        check=True,
        capture_output=True,
    )
    (repo_dir / "README.txt").write_text("initial\n", encoding="utf-8")
    if commit:
        subprocess.run(["git", "-C", str(repo_dir), "add", "."], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(repo_dir), "commit", "-m", "Initial commit"],
            check=True,
            capture_output=True,
        )


def unshare_bind_supported() -> bool:
    """Return True if unshare -Urnm + mount --bind works in this environment."""
    if shutil.which("unshare") is None or shutil.which("mount") is None:
        return False
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "src")
        dst = os.path.join(td, "dst")
        os.makedirs(src)
        os.makedirs(dst)
        res = subprocess.run(
            ["unshare", "-Urnm", "sh", "-c", f'mount --bind "{src}" "{dst}"'],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0


def build_namespace_runner(script_path: Path, repo: Path, dest: Path) -> str:
    """Return a clean Python snippet to run git-drive-sync interactively inside unshare."""
    return (
        "import importlib.util, sys; "
        "from importlib.machinery import SourceFileLoader; "
        "from unittest import mock; "
        f"loader = SourceFileLoader('gds_ns', {str(script_path)!r}); "
        "spec = importlib.util.spec_from_loader(loader.name, loader); "
        "mod = importlib.util.module_from_spec(spec); "
        "sys.modules[loader.name] = mod; "
        "loader.exec_module(mod); "
        "mock.patch.object(sys.stdin, 'isatty', return_value=True).start(); "
        "mock.patch('builtins.input', return_value='y').start(); "
        f"sys.exit(mod.run_cli([{str(repo)!r}, {str(dest)!r}]))"
    )


class Review4RegressionTests(unittest.TestCase):
    """Regression suite verifying BUG-013 through BUG-018 and Section 3 Drive hardening."""

    def setUp(self) -> None:
        self.mod = load_module()
        self._tmp = tempfile.TemporaryDirectory(prefix="gds-r4-reg-")
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @unittest.skipUnless(unshare_bind_supported(), "unshare -Urnm bind mount unavailable")
    def test_bug013a_reject_bind_mount_dest_to_repo_subdir(self) -> None:
        """BUG-013(a): Local dest bind-mounted to repo/nested must be rejected without deleting ignored files."""
        repo = self.base / "repo"
        init_repo(repo)
        (repo / ".gitignore").write_text("nested/ignored.txt\n", encoding="utf-8")
        nested = repo / "nested"
        nested.mkdir()
        (nested / "tracked.txt").write_text("tracked\n", encoding="utf-8")
        ignored = nested / "ignored.txt"
        ignored.write_text("keep-me\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(repo), "add", ".gitignore", "nested/tracked.txt"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-m", "Add nested"],
            check=True,
            capture_output=True,
        )

        dest = self.base / "dest"
        dest.mkdir()
        py_code = build_namespace_runner(SCRIPT_PATH, repo, dest)
        res = subprocess.run(
            [
                "unshare",
                "-Urnm",
                "sh",
                "-c",
                f'mount --bind "{nested}" "{dest}" && "{sys.executable}" -c "$1"',
                "_",
                py_code,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 4, msg=f"rc={res.returncode}\nstdout={res.stdout}\nstderr={res.stderr}")
        self.assertTrue(ignored.exists(), "BUG-013(a): ignored.txt inside repo/nested was deleted!")
        self.assertEqual(ignored.read_text(encoding="utf-8"), "keep-me\n")
        self.assertFalse((nested / ".git").exists(), "BUG-013(a): .git was written into repo/nested!")

    @unittest.skipUnless(unshare_bind_supported(), "unshare -Urnm bind mount unavailable")
    def test_bug013b_reject_bind_mount_outside_into_repo_subdir(self) -> None:
        """BUG-013(b): Outside dir bind-mounted onto repo/nested must be rejected without copying external.txt."""
        repo = self.base / "repo"
        init_repo(repo)
        nested = repo / "nested"
        nested.mkdir()
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "external.txt").write_text("external-secret-data\n", encoding="utf-8")
        dest = self.base / "dest"
        dest.mkdir()

        py_code = build_namespace_runner(SCRIPT_PATH, repo, dest)
        res = subprocess.run(
            [
                "unshare",
                "-Urnm",
                "sh",
                "-c",
                f'mount --bind "{outside}" "{nested}" && "{sys.executable}" -c "$1"',
                "_",
                py_code,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 4, msg=f"rc={res.returncode}\nstdout={res.stdout}\nstderr={res.stderr}")
        self.assertFalse(
            (dest / "nested" / "external.txt").exists(),
            "BUG-013(b): external.txt from bind-mounted outside dir was copied to dest!",
        )

    def test_bug014_reject_destination_content_change_between_preview_and_approval(self) -> None:
        """BUG-014: Any destination change (new file, empty dir, delete, same-size edit) during approval must abort."""
        repo = self.base / "repo"
        init_repo(repo)

        # Case 1: New unapproved file created during input()
        dest1 = self.base / "dest1"
        dest1.mkdir()
        unapproved_file = dest1 / "unapproved-new-file.txt"

        def add_file(_prompt: str) -> str:
            unapproved_file.write_text("do not delete\n", encoding="utf-8")
            return "y"

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=add_file),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc1 = self.mod.run_cli([str(repo), str(dest1)])
        self.assertNotEqual(rc1, 0)
        self.assertTrue(unapproved_file.exists(), "BUG-014: unapproved file was deleted!")

        # Case 2: Empty folder added during input()
        dest2 = self.base / "dest2"
        dest2.mkdir()
        unapproved_dir = dest2 / "unapproved-empty-dir"

        def add_dir(_prompt: str) -> str:
            unapproved_dir.mkdir()
            return "y"

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=add_dir),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc2 = self.mod.run_cli([str(repo), str(dest2)])
        self.assertNotEqual(rc2, 0)
        self.assertTrue(unapproved_dir.exists(), "BUG-014: unapproved empty dir was deleted!")

        # Case 3: Existing file deleted during input()
        dest3 = self.base / "dest3"
        dest3.mkdir()
        pre_existing = dest3 / "pre.txt"
        pre_existing.write_text("AAAA\n", encoding="utf-8")

        def delete_file(_prompt: str) -> str:
            pre_existing.unlink()
            return "y"

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=delete_file),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc3 = self.mod.run_cli([str(repo), str(dest3)])
        self.assertNotEqual(rc3, 0)

        # Case 4: Same-size content modification during input()
        dest4 = self.base / "dest4"
        dest4.mkdir()
        same_size = dest4 / "same.txt"
        same_size.write_text("AAAA\n", encoding="utf-8")

        def modify_same_size(_prompt: str) -> str:
            same_size.write_text("BBBB\n", encoding="utf-8")
            return "y"

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=modify_same_size),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc4 = self.mod.run_cli([str(repo), str(dest4)])
        self.assertNotEqual(rc4, 0)
        self.assertEqual(same_size.read_text(encoding="utf-8"), "BBBB\n")

    def test_bug015_detect_missing_essential_git_dirs_in_post_sync_verify(self) -> None:
        """BUG-015: Post-sync verification must fail if essential empty .git directories are missing."""
        repo = self.base / "precommit_repo"
        init_repo(repo, commit=False)
        dest_clean = self.base / "dest_clean"
        dest_clean.mkdir()

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc_clean = self.mod.run_cli([str(repo), str(dest_clean)])
        self.assertEqual(rc_clean, 0)
        git_res = subprocess.run(
            ["git", "-C", str(dest_clean), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(git_res.returncode, 0, msg=git_res.stderr)

        dest_broken = self.base / "dest_broken"
        dest_broken.mkdir()
        real_sync = self.mod.run_rclone_sync

        def sync_then_delete_git_dirs(rclone_bin, snapshot_dir, dest, *, verbose):
            real_sync(rclone_bin, snapshot_dir, dest, verbose=verbose)
            shutil.rmtree(dest_broken / ".git" / "objects")
            shutil.rmtree(dest_broken / ".git" / "refs")

        out = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch.object(self.mod, "run_rclone_sync", side_effect=sync_then_delete_git_dirs),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            rc_broken = self.mod.run_cli([str(repo), str(dest_broken)])

        self.assertNotEqual(rc_broken, 0, msg=f"stdout={out.getvalue()}\nstderr={err.getvalue()}")
        self.assertNotIn("Synchronization completed successfully.", out.getvalue())

    def test_bug016_reject_tmpdir_inside_repo_or_dest_without_modifying_mtime(self) -> None:
        """BUG-016: tempfile.tempdir pointing to repo or dest must fail before creating anything or changing mtime."""
        repo = self.base / "repo"
        init_repo(repo)
        dest = self.base / "dest"
        dest.mkdir()

        old_tempdir = tempfile.tempdir
        try:
            repo_mtime_before = os.stat(repo).st_mtime_ns
            tempfile.tempdir = str(repo)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                rc_repo = self.mod.run_cli(["--dry-run", str(repo), str(dest)])
            repo_mtime_after = os.stat(repo).st_mtime_ns
            self.assertNotEqual(rc_repo, 0)
            self.assertEqual(
                repo_mtime_before,
                repo_mtime_after,
                "BUG-016: repo mtime changed when tempfile.tempdir pointed to repo!",
            )

            dest_mtime_before = os.stat(dest).st_mtime_ns
            tempfile.tempdir = str(dest)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                rc_dest = self.mod.run_cli(["--dry-run", str(repo), str(dest)])
            dest_mtime_after = os.stat(dest).st_mtime_ns
            self.assertNotEqual(rc_dest, 0)
            self.assertEqual(
                dest_mtime_before,
                dest_mtime_after,
                "BUG-016: dest mtime changed when tempfile.tempdir pointed to dest!",
            )
        finally:
            tempfile.tempdir = old_tempdir

    def test_bug017_reject_malformed_lsjson_and_error_logs(self) -> None:
        """BUG-017: Malformed lsjson entries, missing Path/IsDir, invalid hashes, and rc=0 errors must fail."""
        dest = self.mod.Destination(raw="/tmp/fake-dest", is_remote=False, local_path=Path("/tmp/fake-dest"))

        bad_payloads = [
            "[null]",
            '[{"IsDir": false}]',
            '[{"Path": "a.txt"}]',
            '[{"Path": "a.txt", "IsDir": "no", "Hashes": {"md5": "d41d8cd98f00b204e9800998ecf8427e"}}]',
            '[{"Path": "a.txt", "IsDir": false, "Hashes": {"md5": "not-a-valid-md5"}}]',
        ]
        for payload in bad_payloads:
            fake_proc = subprocess.CompletedProcess(
                args=["rclone", "lsjson"],
                returncode=0,
                stdout=payload,
                stderr="",
            )
            with mock.patch.object(self.mod, "run_rclone", return_value=fake_proc):
                with self.assertRaises(self.mod.SyncError, msg=f"Should reject payload: {payload}"):
                    self.mod.inspect_destination_objects("rclone", dest, "md5", require_hashes=True)

        err_proc = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=0,
            stdout="[]",
            stderr="2026/12/23 00:00:00 ERROR : a.txt: Failed to read hash",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=err_proc):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects("rclone", dest, "md5", require_hashes=True)

        remote_dest = self.mod.Destination(
            raw="gdrive:Projects/App",
            is_remote=True,
            remote_name="gdrive",
            remote_path="Projects/App",
        )
        generic_nf = subprocess.CompletedProcess(
            args=["rclone", "lsjson"],
            returncode=1,
            stdout="",
            stderr="2026/12/23 00:00:00 Failed to lsjson: didn't find section in config file (remote not found)",
        )
        with mock.patch.object(self.mod, "run_rclone", return_value=generic_nf):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects("rclone", remote_dest, "md5", require_hashes=True)

    def test_bug018_reject_unhashable_rclone_filename_before_transfer(self) -> None:
        """BUG-018: Unhashable filename a\\u201b\\u240ab must be rejected BEFORE any transfer or destination write."""
        repo = self.base / "repo"
        init_repo(repo)
        (repo / "a\u201b\u240ab").write_text("tricky\n", encoding="utf-8")
        (repo / "normal.txt").write_text("new-content\n", encoding="utf-8")

        dest = self.base / "dest"
        dest.mkdir()
        (dest / "existing.txt").write_text("untouched\n", encoding="utf-8")

        sync_called = False
        real_sync = self.mod.run_rclone_sync

        def spy_sync(*args, **kwargs):
            nonlocal sync_called
            sync_called = True
            return real_sync(*args, **kwargs)

        with (
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch.object(self.mod, "run_rclone_sync", side_effect=spy_sync),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            rc = self.mod.run_cli([str(repo), str(dest)])

        self.assertNotEqual(rc, 0)
        self.assertFalse(sync_called, "BUG-018: rclone sync was started before rejecting unhashable snapshot file!")
        self.assertEqual((dest / "existing.txt").read_text(encoding="utf-8"), "untouched\n")
        self.assertFalse((dest / "normal.txt").exists())

    def test_section3_drive_shortcuts_duplicates_identity_and_flags(self) -> None:
        """Section 3: Google Drive shortcuts, duplicate names/IDs, Google Docs, identity drift, and Drive flags."""
        self.assertTrue(
            hasattr(self.mod, "rclone_drive_safety_flags"),
            "Section 3: rclone_drive_safety_flags helper is missing",
        )
        remote_dest = self.mod.Destination(
            raw="gdrive:Projects/MyApp",
            is_remote=True,
            remote_name="gdrive",
            remote_path="Projects/MyApp",
        )
        flags = self.mod.rclone_drive_safety_flags(remote_dest)
        self.assertIn("--drive-use-trash=true", flags)
        self.assertIn("--drive-skip-shortcuts=false", flags)
        self.assertIn("--drive-skip-gdocs=false", flags)
        self.assertIn("--drive-import-formats=", flags)

        shortcut_payload = json.dumps(
            [
                {
                    "Path": "sub",
                    "Name": "sub",
                    "IsDir": True,
                    "ID": "targetFolderId123\tshortcutId456",
                    "MimeType": "inode/directory",
                }
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, shortcut_payload, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects("rclone", remote_dest, "md5", require_hashes=True)

        gdoc_payload = json.dumps(
            [
                {
                    "Path": "notes.docx",
                    "Name": "notes.docx",
                    "IsDir": False,
                    "ID": "docId123",
                    "MimeType": "application/vnd.google-apps.document",
                    "Hashes": {"md5": "d41d8cd98f00b204e9800998ecf8427e"},
                }
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, gdoc_payload, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects("rclone", remote_dest, "md5", require_hashes=True)

        dup_id_payload = json.dumps(
            [
                {
                    "Path": "a.txt",
                    "Name": "a.txt",
                    "IsDir": False,
                    "ID": "sameObjId999",
                    "MimeType": "text/plain",
                    "Hashes": {"md5": "d41d8cd98f00b204e9800998ecf8427e"},
                },
                {
                    "Path": "b.txt",
                    "Name": "b.txt",
                    "IsDir": False,
                    "ID": "sameObjId999",
                    "MimeType": "text/plain",
                    "Hashes": {"md5": "d41d8cd98f00b204e9800998ecf8427e"},
                },
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, dup_id_payload, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects("rclone", remote_dest, "md5", require_hashes=True)

        self.assertTrue(
            hasattr(self.mod, "inspect_drive_path_and_identity"),
            "Section 3: inspect_drive_path_and_identity helper is missing",
        )
        dup_parent = json.dumps(
            [
                {"Path": "Projects", "Name": "Projects", "IsDir": True, "ID": "id1", "MimeType": "inode/directory"},
                {"Path": "Projects", "Name": "Projects", "IsDir": True, "ID": "id2", "MimeType": "inode/directory"},
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, dup_parent, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_drive_path_and_identity("rclone", remote_dest)

        shortcut_parent = json.dumps(
            [
                {
                    "Path": "Projects",
                    "Name": "Projects",
                    "IsDir": True,
                    "ID": "realTargetId\tshortcutId",
                    "MimeType": "inode/directory",
                }
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, shortcut_parent, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_drive_path_and_identity("rclone", remote_dest)

    def test_bug013_mountinfo_allows_separate_partitions_and_rejects_bind_overlap(self) -> None:
        """BUG-013 unit: separate partitions are allowed while bind-mount overlaps are rejected."""
        mountinfo_text = "\n".join(
            [
                "20 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw",
                "21 20 8:2 / /home rw,relatime - ext4 /dev/sda2 rw",
                "22 20 8:3 / /mnt/backup rw,relatime - ext4 /dev/sdb1 rw",
                "23 20 8:2 /user/repo/nested /tmp/bound_dest rw,relatime - ext4 /dev/sda2 rw",
            ]
        )
        mounts = self.mod.parse_mountinfo(mountinfo_text)
        # Normal repo on /home (8:2) syncing to /mnt/backup (8:3) must be allowed.
        self.mod.validate_local_mount_isolation(
            Path("/home/user/repo"),
            Path("/mnt/backup/dest"),
            mounts,
        )
        # Bind mount of /home/user/repo/nested at /tmp/bound_dest must be rejected.
        with self.assertRaises(self.mod.SyncError):
            self.mod.validate_local_mount_isolation(
                Path("/home/user/repo"),
                Path("/tmp/bound_dest"),
                mounts,
            )

    def test_section3_drive_identity_drift_and_missing_id_rejected(self) -> None:
        """Section 3: Drive folder ID change between preview & approval and missing Drive ID must abort."""
        remote_dest = self.mod.Destination(
            raw="gdrive:Projects/MyApp",
            is_remote=True,
            remote_name="gdrive",
            remote_path="Projects/MyApp",
        )
        # Missing ID when require_drive_ids=True must be rejected.
        no_id_payload = json.dumps(
            [
                {
                    "Path": "a.txt",
                    "Name": "a.txt",
                    "IsDir": False,
                    "Hashes": {"md5": "d41d8cd98f00b204e9800998ecf8427e"},
                }
            ]
        )
        with mock.patch.object(
            self.mod,
            "run_rclone",
            return_value=subprocess.CompletedProcess(["rclone"], 0, no_id_payload, ""),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.inspect_destination_objects(
                    "rclone",
                    remote_dest,
                    "md5",
                    require_hashes=True,
                    require_drive_ids=True,
                )

        # Ancestor/target folder ID drift between preview and approval must fail verify_destination_unchanged.
        expected_identity = self.mod.DestinationIdentity(
            is_remote=True,
            remote_name="gdrive",
            remote_type="drive",
            backend_name="gdrive",
            backend_root="",
            backend_string="Google drive root ''",
            backend_hashes=("md5",),
            remote_ancestor_chain=(("Projects", "folderA"), ("Projects/MyApp", "folderB_old")),
            remote_target_exists=True,
        )
        drifted_identity = self.mod.DestinationIdentity(
            is_remote=True,
            remote_name="gdrive",
            remote_type="drive",
            backend_name="gdrive",
            backend_root="",
            backend_string="Google drive root ''",
            backend_hashes=("md5",),
            remote_ancestor_chain=(("Projects", "folderA"), ("Projects/MyApp", "folderB_NEW")),
            remote_target_exists=True,
        )
        fake_backend = self.mod.BackendInfo(
            name="gdrive",
            root="",
            string="Google drive root ''",
            hashes=frozenset({"md5"}),
            case_insensitive=False,
            duplicate_files=True,
        )
        with mock.patch.object(
            self.mod,
            "validate_destination",
            return_value=(True, fake_backend, "md5", drifted_identity),
        ):
            with self.assertRaises(self.mod.SyncError):
                self.mod.verify_destination_unchanged(
                    "rclone",
                    self.base,
                    "gdrive:Projects/MyApp",
                    expected_identity,
                )


if __name__ == "__main__":
    unittest.main()
