"""Regression tests for Round 3 independent review findings (BUG-007 to BUG-012)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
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
    loader = importlib.machinery.SourceFileLoader("git_drive_sync_reg3", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


gds = load_module()


def pick_ephemeral_port() -> int:
    """Bind to 127.0.0.1:0 to obtain an unused loopback port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_tcp(host: str, port: int, timeout: float = 5.0) -> bool:
    """Wait until a loopback TCP port accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.2)
            if sock.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.05)
    return False


class TestReview3Regressions(unittest.TestCase):
    """Regression tests reproducing BUG-007 through BUG-012."""

    def setUp(self) -> None:
        self.git_bin = shutil.which("git")
        self.rclone_bin = shutil.which("rclone")
        if self.git_bin is None or self.rclone_bin is None:
            self.skipTest("git and rclone are required for regression tests")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="gds-reg3-"))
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

    def test_bug007_reject_sftp_loopback_remote(self) -> None:
        """BUG-007: sftp remote pointing to loopback server serving repo must be rejected."""
        parent = self.tmpdir / "served"
        repo = parent / "repo"
        self._init_repo(repo)
        (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        (repo / "ignored.txt").write_text("DO NOT DELETE\n", encoding="utf-8")
        self._git(repo, ["add", ".gitignore"])
        self._git(repo, ["commit", "-m", "init"])

        port = pick_ephemeral_port()
        srv = subprocess.Popen(
            [
                self.rclone_bin,
                "serve",
                "sftp",
                str(parent),
                "--addr",
                f"127.0.0.1:{port}",
                "--user",
                "testuser",
                "--pass",
                "testpass",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            self.assertTrue(wait_for_tcp("127.0.0.1", port), "rclone serve sftp failed to start")
            obscured = subprocess.run(
                [self.rclone_bin, "obscure", "testpass"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            rclone_conf = self.tmpdir / "rclone.conf"
            rclone_conf.write_text(
                f"[loop]\ntype = sftp\nhost = 127.0.0.1\nport = {port}\n"
                f"user = testuser\npass = {obscured}\n",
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
                rc = gds.run_cli([str(repo), "loop:repo"])

            self.assertNotEqual(rc, 0, f"Expected sftp remote to be rejected; stdout={buf.getvalue()}")
            self.assertTrue((repo / "ignored.txt").exists(), "Source ignored.txt was deleted via SFTP!")
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv.kill()
            if srv.stdout:
                srv.stdout.close()
            if srv.stderr:
                srv.stderr.close()

    def test_bug008_reject_local_destination_hardlink(self) -> None:
        """BUG-008: hard link in local destination pointing to source ignored file must be rejected."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        self._init_repo(repo)
        dest.mkdir()

        (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        (repo / "ignored.txt").write_text("DO NOT CHANGE", encoding="utf-8")
        (repo / "file.txt").write_text("new data", encoding="utf-8")
        self._git(repo, ["add", ".gitignore", "file.txt"])
        self._git(repo, ["commit", "-m", "init"])

        os.link(repo / "ignored.txt", dest / "file.txt")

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

        self.assertNotEqual(rc, 0, "Expected hard-linked destination file to be rejected")
        self.assertEqual(
            (repo / "ignored.txt").read_text(encoding="utf-8"),
            "DO NOT CHANGE",
            "Source ignored.txt was overwritten via hard link!",
        )

    def test_bug009_reject_destination_swap_between_preview_and_approval(self) -> None:
        """BUG-009: replacing dest with symlink to repo during input() must abort before sync."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        backup = self.tmpdir / "dest_backup"
        self._init_repo(repo)
        dest.mkdir()

        (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        (repo / "ignored.txt").write_text("DO NOT DELETE\n", encoding="utf-8")
        (repo / "a.txt").write_text("hello\n", encoding="utf-8")
        self._git(repo, ["add", ".gitignore", "a.txt"])
        self._git(repo, ["commit", "-m", "init"])

        def swap_and_approve(_prompt: str = "") -> str:
            dest.rename(backup)
            dest.symlink_to(repo)
            return "y"

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", side_effect=swap_and_approve),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), str(dest)])

        self.assertNotEqual(rc, 0, "Expected swapped destination to be rejected after approval")
        self.assertTrue((repo / "ignored.txt").exists(), "Source ignored.txt was deleted after swap!")

    def test_bug010_detect_missing_per_object_hash_on_webdav(self) -> None:
        """BUG-010: per-object missing hash on WebDAV owncloud must be detected and rejected."""
        parent = self.tmpdir / "webdav_root"
        dest_dir = parent / "dest"
        dest_dir.mkdir(parents=True)
        (dest_dir / "tracked.txt").write_text("SAMPLE", encoding="utf-8")

        port = pick_ephemeral_port()
        srv = subprocess.Popen(
            [
                self.rclone_bin,
                "serve",
                "webdav",
                str(parent),
                "--addr",
                f"127.0.0.1:{port}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            self.assertTrue(wait_for_tcp("127.0.0.1", port), "rclone serve webdav failed to start")
            rclone_conf = self.tmpdir / "rclone.conf"
            rclone_conf.write_text(
                f"[wd]\ntype = webdav\nurl = http://127.0.0.1:{port}\nvendor = owncloud\n",
                encoding="utf-8",
            )
            run_env = self.env.copy()
            run_env["RCLONE_CONFIG"] = str(rclone_conf)

            # Independently verify per-object hash validation rejects missing hashes.
            self.assertTrue(
                hasattr(gds, "inspect_destination_objects"),
                "inspect_destination_objects helper missing (BUG-010 unfixed)",
            )
            dest = gds.Destination(raw="wd:dest", is_remote=True, remote_name="wd", remote_path="dest")
            with mock.patch.dict(os.environ, run_env, clear=False):
                with self.assertRaises(gds.SyncError) as ctx:
                    gds.inspect_destination_objects(self.rclone_bin, dest, "md5", require_hashes=True)
                self.assertIn("checksum", str(ctx.exception).lower())
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv.kill()
            if srv.stdout:
                srv.stdout.close()
            if srv.stderr:
                srv.stderr.close()

    def test_bug011a_unknown_json_log_does_not_report_zero_changes(self) -> None:
        """BUG-011(a): valid JSON with unknown msg must not yield parsed=True with 0 counts."""
        dest = gds.Destination(raw="/tmp/fake-dest", is_remote=False, local_path=Path("/tmp/fake-dest"))
        unknown_json = json.dumps(
            {
                "level": "warning",
                "msg": "Unknown dry-run deletion format",
                "object": "important.txt",
            }
        )
        fake_res = subprocess.CompletedProcess([], 0, stdout="", stderr=unknown_json + "\n")
        with (
            mock.patch.object(gds, "run_rclone", return_value=fake_res),
            mock.patch.object(gds, "list_destination_files", return_value=set()),
        ):
            preview = gds.run_rclone_preview(self.rclone_bin, Path("/tmp/snap"), dest, verbose=False)

        self.assertFalse(preview.parsed, "Unknown JSON log must set parsed=False")
        self.assertIsNone(preview.deleted_files)
        self.assertTrue(
            any("important.txt" in line or "Unknown dry-run deletion format" in line for line in preview.raw_lines),
            f"Unknown JSON line was dropped: {preview.raw_lines}",
        )

    def test_bug011b_empty_destination_dir_deletion_shown_in_preview(self) -> None:
        """BUG-011(b): destination-only empty directory deletion must be shown in preview."""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        self._init_repo(repo)
        dest.mkdir()
        (repo / "a.txt").write_text("hello\n", encoding="utf-8")
        self._git(repo, ["add", "a.txt"])
        self._git(repo, ["commit", "-m", "init"])
        (dest / "empty-only").mkdir()

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli(["--dry-run", str(repo), str(dest)])

        out = buf.getvalue()
        self.assertEqual(rc, 0, err.getvalue() + out)
        self.assertIn("empty-only", out, f"Empty directory deletion not shown in preview:\n{out}")

    def test_bug012_cleanup_failure_during_real_sync_does_not_print_success(self) -> None:
        """BUG-012: real sync with rmtree OSError must not print 'Synchronization completed successfully.'"""
        repo = self.tmpdir / "repo"
        dest = self.tmpdir / "dest"
        self._init_repo(repo)
        dest.mkdir()
        (repo / "a.txt").write_text("hello\n", encoding="utf-8")
        self._git(repo, ["add", "a.txt"])
        self._git(repo, ["commit", "-m", "init"])

        buf = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.env, clear=False),
            mock.patch.object(gds.sys.stdin, "isatty", return_value=True),
            mock.patch("builtins.input", return_value="y"),
            mock.patch.object(gds.shutil, "rmtree", side_effect=OSError("disk busy")),
            mock.patch("sys.stdout", buf),
            mock.patch("sys.stderr", err),
        ):
            rc = gds.run_cli([str(repo), str(dest)])

        out = buf.getvalue()
        self.assertNotEqual(rc, 0)
        self.assertNotIn(
            "Synchronization completed successfully.",
            out,
            f"Premature success message printed despite cleanup failure:\n{out}",
        )

    def test_section3_reject_destination_duplicate_paths(self) -> None:
        """Section 3: duplicate paths in destination lsjson must be rejected."""
        self.assertTrue(
            hasattr(gds, "inspect_destination_objects"),
            "inspect_destination_objects helper missing",
        )
        dest = gds.Destination(raw="gdrive:Projects/App", is_remote=True, remote_name="gdrive", remote_path="Projects/App")
        dup_json = json.dumps(
            [
                {"Path": "dup.txt", "IsDir": False, "Hashes": {"md5": "abc"}},
                {"Path": "dup.txt", "IsDir": False, "Hashes": {"md5": "def"}},
            ]
        )
        fake_res = subprocess.CompletedProcess([], 0, stdout=dup_json, stderr="")
        with mock.patch.object(gds, "run_rclone", return_value=fake_res):
            with self.assertRaises(gds.SyncError) as ctx:
                gds.inspect_destination_objects(self.rclone_bin, dest, "md5", require_hashes=True)
            self.assertIn("duplicate", str(ctx.exception).lower())


if __name__ == "__main__":
    unittest.main()
