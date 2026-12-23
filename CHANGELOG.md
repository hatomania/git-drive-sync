# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0]

### Added
- Initial implementation of `git-drive-sync` version `0.1.0`.
- Single-file Python 3.10+ CLI using only the Python standard library.
- One-way mirror synchronization of local Git repositories (including `.git`, uncommitted changes, staged changes, and non-ignored untracked files) to Google Drive (`drive`) remotes via `rclone` and safe local directories for testing.
- Git ignore rule delegation via `git ls-files --cached --others --exclude-standard -z`.
- Isolated temporary snapshot staging with pre-creation `TMPDIR` safety validation, consistency checks, `O_NOFOLLOW | O_NONBLOCK` safe file opening, pre-transfer manifest verification, and verified cleanup.
- Mandatory backend-level and per-object checksum verification (`rclone lsjson --hash`) plus post-sync file, checksum, and directory verification.
- Mandatory dry-run preview (distinguishing file and empty-directory deletions), interactive `[y/N]` confirmation (no `--yes` bypass), and full post-approval destination identity and inventory comparison.
- Unit tests (`tests/test_unit.py`), real Git/rclone local integration tests (`tests/test_integration.py`), and Round 2 / Round 3 / Round 4 / Round 5 regression suites (`tests/test_regression_review2.py`, `tests/test_regression_review3.py`, `tests/test_regression_review4.py`, `tests/test_regression_review5.py`).
- GitHub Actions CI workflow (`.github/workflows/ci.yml`) targeting Python 3.10, 3.12, and 3.14.
- English (`README.md`) and Japanese (`README.ja.md`) documentation with Google Drive prerequisites and real-machine verification steps.

### Fixed (Review 2 — pre-release hardening)
- **BUG-001 (Critical)**: Replaced backend blocklist with an allowlist to reject `union` and other wrapper/local backends.
- **BUG-002 (Critical)**: Added full path-component symlink validation (`inspect_path_components`) and `O_NOFOLLOW` descriptor-walk opening (`safe_open_regular_nofollow`).
- **BUG-003 (High)**: Normalized empty and `.` segments before rejecting remote root destinations (`remote:/./`, `remote:././`, `remote://.`).
- **BUG-004 (High)**: Preserved essential `.git` directories (`.git/objects`, `.git/refs`, etc.) and passed `--create-empty-src-dirs`.
- **BUG-005 (High)**: Rejected unsupported `RCLONE_*` environment variables (permitting only `RCLONE_CONFIG`, `RCLONE_CONFIG_PASS`, `RCLONE_PASSWORD_COMMAND`).
- **BUG-006 (High)**: Re-collected `.git` file listings alongside worktree listings and checked `st_dev`, `st_ino`, `st_size`, and `st_mtime_ns` during snapshot verification.

### Fixed (Review 3 — pre-release hardening)
- **BUG-007 (Critical)**: Narrowed v0.1.0 remote backend allowlist (`ALLOWED_REMOTE_TYPES`) strictly to Google Drive (`drive`). Other cloud backends are deferred to future versions.
- **BUG-008 (Critical)**: Added full local destination inspection (`inspect_local_destination`) before preview and right after approval, rejecting symlink ancestors/entries, special files, source/ancestor `(st_dev, st_ino)` overlaps, and existing hard-linked regular files (`st_nlink > 1`).
- **BUG-009 (Critical)**: Captured destination identity (`DestinationIdentity`) before preview and re-validated immediately after user approval (`verify_destination_unchanged`).
- **BUG-010 (High)**: Added pre-sync per-object checksum verification (`inspect_destination_objects`) and post-sync integrity verification (`verify_post_sync_integrity`) using `rclone lsjson --recursive --hash --hash-type <algo>`.
- **BUG-011 (High)**: Hardened dry-run JSON log parsing to reject fatal/error entries, never fabricate `0` counts on unrecognized JSON warnings/messages, and report empty-directory deletions (`Deleted dirs`).
- **BUG-012 (Medium)**: Executed temporary snapshot cleanup before printing final completion messages so cleanup failures never emit `Synchronization completed successfully.`.

### Fixed (Review 4 — pre-release hardening)
- **BUG-013 (Critical)**: Added unprivileged Linux `/proc/self/mountinfo` parsing (`parse_mountinfo`, `validate_source_mounts`, `validate_local_mount_isolation`) plus full source-subtree `(st_dev, st_ino)` overlap detection (`collect_subtree_dir_dev_inos`) to reject bind mounts of source subdirectories as local destinations and external bind mounts inside the source repository, while still allowing normal repositories on separate partitions.
- **BUG-014 (High)**: Added full post-approval destination inventory comparison (`post_approval_objects != dest_objects`) comparing existence, file paths, per-object hashes, directories, and remote object IDs, plus preview-vs-inventory cross-checking. Any change between preview and approval invalidates approval and aborts without syncing.
- **BUG-015 (High)**: Extended `verify_post_sync_integrity()` to verify the full directory set (including `ESSENTIAL_GIT_DIRS` such as `.git/objects` and `.git/refs`) in addition to files and per-object checksums.
- **BUG-016 (Medium)**: Added `select_safe_temp_parent()` to validate `tempfile.tempdir` / `TMPDIR` / `TEMP` / `TMP` and system temp candidates against source and destination paths, inodes, and mounts *before* creating any temporary directory or calling `tempfile.gettempdir()`, preventing `mtime` changes inside `repo` or `dest` even in `--dry-run`.
- **BUG-017 (High)**: Hardened `inspect_destination_objects()` to strictly validate JSON list schema, non-empty `Path`, boolean `IsDir`, exact hex checksum lengths, and stderr error logs even on exit code `0`, and narrowed missing-directory detection (`is_directory_not_found_error`) so generic `"not found"` errors are never misclassified as an empty destination.
- **BUG-018 (Medium)**: Added pre-transfer `build_and_verify_snapshot_manifest()` that independently hashes snapshot files in Python and verifies 1-to-1 canonical path and per-path checksum parity with `rclone lsjson` *before* preview or transfer, rejecting unrepresentable/unhashable filenames (e.g. `a‛␊b`) before modifying the destination.
- **Google Drive Safety Hardening (Review 4 Section 3)**:
  - Added `inspect_drive_path_and_identity()` to walk Google Drive ancestor folders down to the target, rejecting folder shortcuts (composite `ID` with `\t` or `application/vnd.google-apps.shortcut`), duplicate/colliding folder names, file targets, and cyclic/duplicate IDs, and recording exact ancestor/target folder IDs in `DestinationIdentity` for post-approval drift detection.
  - Rejected shortcuts, native Google Workspace documents (`application/vnd.google-apps.*` other than folders), duplicate target IDs, and missing Drive IDs inside the destination.
  - Added `rclone_drive_safety_flags()` on all Google Drive inspection and sync invocations without reading or modifying `rclone.conf`.

### Fixed (Review 5 — pre-release hardening)
- **BUG-019 (High)**: Hardened source file collection so unreadable directories/files can never be mistaken for deleted files:
  - Added an `onerror` handler to `os.walk` and `os.lstat` error handling in `collect_git_dir_files()` (applied to both pre-copy collection and post-copy rescan), aborting immediately on unreadable `.git` subtrees such as `.git/objects/<2-hex>` or `.git/private-metadata`.
  - Updated `collect_worktree_files()` to reject non-empty stderr from `git ls-files --cached --others --exclude-standard -z` even on exit code `0` (with secret redaction via `sanitize_error_text`), preventing permission-denied untracked directories from triggering unintended destination deletions while preserving normal `.gitignore` and genuine deletion behavior.
- **BUG-020 (Medium)**: Cross-checked `dest_exists` in `inspect_destination_objects()` so an independently verified non-existent local destination skips `rclone lsjson` cleanly (avoiding false rejection from `rclone`'s `NOTICE: Config file ... not found - using defaults` when `RCLONE_CONFIG` points to a non-existent file), while strictly rejecting any `rclone lsjson` failure (including `rc=3`) when the destination already exists.
- **BUG-021 (High — Google Drive safety hardening based on official rclone docs & code)**:
  - Extended `rclone_drive_safety_flags()` with `--drive-auth-owner-only=false`, `--drive-starred-only=false`, and `--drive-show-all-gdocs=true`.
  - Added `verify_rclone_drive_flag_support()` using `rclone help backend drive` (without reading `rclone.conf` or guessing a minimum version) to reject Google Drive syncs on `rclone` builds lacking `--drive-show-all-gdocs` or other required visibility flags, while keeping older `rclone` builds usable for isolated local-directory tests.
  - Updated `inspect_drive_path_and_identity()` to require the dedicated Google Drive destination folder (and its ancestors) to be pre-created before syncing, guaranteeing a non-empty ancestor + target Drive folder ID chain across preview and approval.
  - Updated `README.md` and `README.ja.md` with pre-created Drive folder and OAuth scope (`drive` vs `drive.file`) prerequisites and an expanded real-machine verification guide (including `--create-empty-src-dirs` restore and `git fsck --full`).

### Documentation
- Expanded bilingual README motivation, use cases, cloud AI workflow, safety guidance and roadmap. Recorded independent and maintainer verification results and finalized the MIT copyright notice. No executable or test changes in the publication preparation.
