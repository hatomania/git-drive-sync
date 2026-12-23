# TEST_REPORT.md

## Test Metadata

- **Date**: 2026-12-23 (JST) / 2026-12-22 (UTC)
- **Project**: `git-drive-sync` version `0.1.0` (Review 5, basis of initial release)
- **AI Roles**:
  - Requirements, initial design, Round 1–4 independent reviews, and Round 2–5 instructions: OpenAI ChatGPT (GPT-6.2)
  - Implementation, testing, and documentation (Rounds 1–5): Google Gemini Task (`exact model version unavailable`)
  - Round 5 independent code review and validation: OpenAI ChatGPT (completed after original implementation testing)
- **Test Environment (Review 5)**:
  - OS: Linux Debian 12.15 (`x86_64`, kernel `6.12.105+`)
  - User: non-root (`euid=1235`; real `chmod 000` permission tests executed without skipping)
  - Python: `3.11.2`
  - Git: `2.39.5`
  - rclone: `v1.60.1-DEV`
  - Isolated namespace support: `unshare -Urnm` + `mount --bind` available (used exclusively inside temporary namespaces; zero host mount or permission changes)
- **Command Executed**:
  ```bash
  python3 -m unittest discover -s tests -v
  ```

## Independent Review History (by OpenAI ChatGPT)

- **Round 1 Review**: Debian 13.7, Python `3.12.16`, Git `2.56.1`, rclone `1.60.1-DEV`. Existing 31/31 passed (`3.021s`); adversarial tests reproduced 6 defects (`BUG-001`–`BUG-006`).
- **Round 2 Review**: Same isolated environment. Verified `0755`, 12 files, exact size/MD5 parity, 39/39 passed (`5.683s`); adversarial tests reproduced 6 defects (`BUG-007`–`BUG-012`).
- **Round 3 Review**: Same isolated environment. Verified `0755`, 13 files, exact size/MD5 parity, 47/47 passed (`9.941s`); adversarial tests reproduced 6 defects (`BUG-013`–`BUG-018`) and Google Drive Section 3 items.
- **Round 4 Review**: Same isolated environment. Verified ZIP (`68,589` bytes, MD5 `1a4787ee5906f9e6894d59335f0b51f4`), `0755`, 14 files, exact size/MD5 parity, **57/57 existing tests passed (`19.327s`, 0 failures, 0 skips)**; additional real Git/rclone tests reproduced `BUG-019` (unreadable `.git`/untracked dirs) and `BUG-020` (missing `RCLONE_CONFIG` + missing local `dest`), and code/official-spec review identified `BUG-021` (Google Drive visibility flags, `--drive-show-all-gdocs`, and unverified missing first-segment parent ID).

## Round 5 Regression Results: Before vs. After Fixes

Executed in this sandbox using `tests/test_regression_review5.py` against the extracted Round 4 baseline ZIP (`baseline-v4`) and the fixed Review 5 script (`git-drive-sync-review5`).

| Test Case | Finding | Before Fix (baseline-v4) | After Fix (review5) | Kind |
| --- | --- | --- | --- | --- |
| `test_bug019a_unreadable_git_object_dir_aborts_and_preserves_dest` | BUG-019(a) (High): `chmod 000` on `repo/.git/objects/<HEAD[:2]>` | **FAIL** (exit `0`, deleted HEAD commit object, broke `git fsck`) | **PASS** (exit `4`, dest object intact, `git fsck --full` rc `0`, sync succeeds after chmod restore) | Real Git + real rclone (non-root) |
| `test_bug019b_unreadable_untracked_dir_aborts_and_normal_delete_still_works` | BUG-019(b) (High): `chmod 000` on non-ignored `untracked-dir` | **FAIL** (exit `0`, deleted `dest/untracked-dir/keep.txt`) | **PASS** (exit `4`, `keep.txt` intact; real deletion mirrors after restore) | Real Git + real rclone (non-root) |
| `test_bug019c_unreadable_git_private_metadata_dir_aborts` | BUG-019(c) (High): `chmod 000` on `.git/private-metadata` | **FAIL** (exit `0`, deleted `dest/.git/private-metadata/keep.txt`) | **PASS** (exit `4`, dest metadata intact) | Real Git + real rclone (non-root) |
| `test_bug019_unit_walk_onerror_and_git_stderr_rejected` | BUG-019 unit: `os.walk` `onerror` & `git ls-files` `rc=0` stderr + redaction | **FAIL** (`SyncError` not raised) | **PASS** (both raise `SyncError`; secret line redacted) | Unit (mocked `os.walk` / `run_git`) |
| `test_bug020_initial_local_sync_with_missing_rclone_config_and_missing_dest` | BUG-020 (Medium): non-existent `RCLONE_CONFIG` + non-existent local `dest` | **FAIL** (exit `1`, rejected `Config file ... not found` NOTICE) | **PASS** (`--dry-run` rc `0` without creating `dest`; initial sync rc `0` + `git fsck` rc `0`; existing `dest` `rc=3` still rejected) | Real Git + real rclone + unit check |
| `test_bug021_drive_visibility_flags_and_rclone_support_check` | BUG-021 (High): `--drive-auth-owner-only=false`, `--drive-starred-only=false`, `--drive-show-all-gdocs=true`, runtime help check | **FAIL** (flags & helper missing) | **PASS** (all flags present; old/real `1.60.1-DEV` Drive help rejected; modern mocked Drive help passes) | Unit + real `rclone help backend drive` |
| `test_bug021_missing_drive_destination_folder_rejected` | BUG-021 (High): missing Drive destination folder (first or child segment) | **FAIL** (returned empty `ancestor_chain` without error) | **PASS** (missing folder rejected with pre-creation guidance; existing folder chain returns all IDs) | Unit (mocked Google Drive responses) |

## Full Suite Summary (Review 5)

| Category | Total | Passed | Failed | Skipped | Not Run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unit tests (`tests/test_unit.py`) | 28 | 28 | 0 | 0 | 0 |
| Local integration tests (`tests/test_integration.py`, real Git + real rclone) | 3 | 3 | 0 | 0 | 0 |
| Review 2 regression tests (`tests/test_regression_review2.py`) | 8 | 8 | 0 | 0 | 0 |
| Review 3 regression tests (`tests/test_regression_review3.py`, incl. loopback SFTP & WebDAV) | 8 | 8 | 0 | 0 | 0 |
| Review 4 regression tests (`tests/test_regression_review4.py`, incl. `unshare -Urnm` bind mounts & mocked Drive) | 10 | 10 | 0 | 0 | 0 |
| Review 5 regression tests (`tests/test_regression_review5.py`, incl. real non-root `chmod 000` & missing `RCLONE_CONFIG`) | 7 | 7 | 0 | 0 | 0 |
| **Total automated tests** | **64** | **64** | **0** | **0** | **0** |

Duration: `13.356s` (exit code `0`, zero failures, zero skips).

## Key Design Decisions & Scope

1. **Unreadable source detection (`BUG-019`)**: Both `os.walk` traversal errors inside `.git` (via `onerror`) and any non-empty stderr from `git ls-files --cached --others --exclude-standard -z` (even with `rc=0`) abort immediately before preview/sync so unreadable files are never treated as deleted.
2. **Local non-existent destination cross-check (`BUG-020`)**: When `inspect_local_destination` independently confirms `local_existed=False`, `inspect_destination_objects` re-verifies local non-existence and returns an empty inventory without calling `rclone lsjson` (preventing false failure on `NOTICE: Config file ... not found - using defaults`). Whenever `dest_exists=True`, any non-zero `rclone lsjson` result (including `rc=3`) is strictly rejected.
3. **Google Drive visibility flags & pre-created destination requirement (`BUG-021`)**:
   - Explicitly fixes `--drive-auth-owner-only=false`, `--drive-starred-only=false`, and `--drive-show-all-gdocs=true` alongside all Round 4 Drive safety flags without reading, parsing, or modifying `rclone.conf`.
   - Dynamically checks `rclone help backend drive` at runtime (without guessing a minimum rclone version) and rejects Google Drive syncs when `--drive-show-all-gdocs` or another required safety flag is unsupported, while keeping local-directory testing functional on older `rclone` builds (`1.60.1-DEV`).
   - Requires the dedicated Google Drive destination folder (and its ancestors) to be pre-created before syncing so every ancestor and target Drive folder ID is captured before preview and verified after approval.
   - Because `rclone.conf` is never read, OAuth scope restrictions (such as `drive.file`, which hides files not created by that rclone client) cannot be automatically verified and are explicitly documented as user prerequisites and real-machine verification items.
   - **Live Google Drive execution was NOT performed in the original implementation sandbox**; live behavior must be verified on a real machine before production use.

## Not Executed / Unverified Items in the Original Implementation Sandbox

- Live Google Drive synchronization, OAuth flow, real Drive API responses for `--drive-show-all-gdocs`, shortcuts, duplicate folders, native Google Workspace documents, empty `.git` directories, and newline filenames.
- CachyOS / Arch Linux and `fish` shell real-machine verification.
- GitHub Actions CI execution (not run during original implementation testing; see the subsequent GitHub Actions verification below).
- Python 3.10, 3.12, and 3.14 runtime testing in this sandbox (tested on Python 3.11.2).
- Network drop, out-of-space, FIFO-swap race, and `SIGKILL` interruption tests.

## Subsequent Independent Verification and Maintainer Acceptance Tests

The following results supplement (rather than replace) the original implementation report above.

### Independent automated re-run

- Review 5 executable and test suite, unchanged from the original submission.
- Debian 13.7, Python 3.12.16, Git 2.56.1, rclone v1.60.1-DEV; non-root.
- All 64 tests passed; zero failures or skips (41.273 seconds for the suite, not a performance benchmark).
- The subsequent v0.2.0 development evaluation was separate and is not part of this release.

### Maintainer-reported live Google Drive tests

Environment: CachyOS, Linux x86_64, fish, rclone v1.76.1; full-visibility Google Drive scope configured by the maintainer. Confirmed through the maintainer's terminal logs; not a direct cloud execution by the independent reviewer.

| Check | Observed result |
| --- | --- |
| Dry-run against empty dedicated folder | 35 expected files; destination remained empty |
| Initial sync | 35 objects including Git metadata; ignored untracked files excluded |
| Subsequent updates | New, modified and deleted files reflected; unchanged run reported zero changes |
| Remote-side drift | Missing file restored, same-size content change corrected, extra file and empty directory removed |
| Partial staging and force-tracked ignored file | Git index and working-tree content preserved separately; tracked ignored file included |
| Restore | Real `git fsck --full` succeeded, commit history and status recovered; ignored output absent |
| Cancellation and validation | Enter and Ctrl+C at approval returned 130; destination content retained; missing remote folder and invalid source rejected (4) |
| Real Android repository | After a prior manual upload, 78 destination-only files and 36 directories identified and removed; post-sync dry-run zero changes |
| Source contents | SHA-256 lists matched before and after the tested syncs; this is not a full filesystem-metadata comparison |

The reported basic live sync and restoration tests passed. Live shortcut/duplicate/native Workspace-object rejection, Trash readback, concurrent external modifications, disconnection during real transfers, and all possible filename/permission cases were not established by the supplied logs. Compatibility with every cloud AI provider and its access environment remains unverified. See the README for verification on each user's environment.

## Final Release Package Audit (2026-12-23 JST)

An independent audit by OpenAI ChatGPT used the publication-preparation package `git-drive-sync-v0.1.0-release.zip`, containing the Review 5 implementation. The package predates the GitHub Actions workflow update and subsequent documentation changes; its checksum does not identify a later GitHub release or tag.

- Package size: 83,385 bytes.
- SHA-256: `4458adbab38861ed100837739959937d95cbbd3bf8a90da77834db58e41dab21`.
- Environment: Debian 13.7, Python 3.12.16, Git 2.56.1, rclone v1.60.1-DEV; non-root.
- Automated test suite: **64/64 passed**, 0 failures, 0 skips, 14.564 seconds (exit code `0`).
- Package and Git checks: all 15 intended files accounted for; executable mode `100755` preserved through an isolated Git commit and clone; `git-drive-sync --version` reported `0.1.0`.

Additional interactive smoke tests used real Git and rclone with disposable local directories:

| Check | Result |
| --- | --- |
| Dry-run | PASS; destination not created |
| Non-interactive approval attempt | PASS; refused with exit code `130` |
| Interactive default-No cancellation | PASS; exit code `130`, destination not created |
| Interactive approval | PASS; synchronization completed, ignored file excluded |
| Repository restoration | PASS; `git fsck --full` succeeded; status, log, unstaged diff, staged diff and index listing matched the source |
| Destination drift and deletion | PASS; same-size modified content corrected and destination-only file removed |
| Source preservation | PASS; regular-file hashes and modes matched before and after tested operations |
| Final dry-run | PASS; zero planned changes |

These are additional local tests, not a repeat of the real Google Drive acceptance tests or proof of atomic synchronization.

## GitHub Actions Verification (2026-12-23 JST)

The maintainer pushed the initial implementation to `hatomania/git-drive-sync` on the `main` branch. The CI workflow (`.github/workflows/ci.yml`) installs Git and rclone and runs `python -m unittest discover -s tests -v` on Ubuntu with a three-version Python matrix.

| CI run | Commit | Duration | Result | Annotations |
| --- | --- | ---: | --- | --- |
| [#1](https://github.com/hatomania/git-drive-sync/actions/runs/51246822556) | `5a92d34` — `feat: add initial git-drive-sync implementation` | 40 s | Success; all three jobs passed | 3 Node.js 20 deprecation warnings |
| [#2](https://github.com/hatomania/git-drive-sync/actions/runs/51248621192) | `2dbd3c4` — `ci: update GitHub Actions for Node.js 24` | 58 s | Success; all three jobs passed | No warning annotations visible in the run summary |

### Python compatibility matrix (CI run #2)

| Runner | Python | Result |
| --- | --- | --- |
| Ubuntu | 3.10 | PASS |
| Ubuntu | 3.12 | PASS |
| Ubuntu | 3.14 | PASS |

The CI-only update replaced `actions/checkout@v4` with `actions/checkout@v7` and `actions/setup-python@v5` with `actions/setup-python@v7`. The second run succeeded after the update, and the earlier deprecation warnings were no longer shown in the supplied summary. No application changes were included in the supplied workflow diff.

Evidence: maintainer-supplied GitHub Actions screenshots and Git terminal output. Individual test logs, exact counts and skips per CI job were not independently inspected; the matrix records job-level success, not 192 independently verified passing tests. The CI workflow does not establish live Google Drive compatibility.

### GitHub repository presentation checks

The maintainer confirmed that the English README renders, the Japanese README link works, Mermaid architecture diagrams render in both languages, GitHub recognizes the MIT license, and the CI badge displays `passing`. These checks concern repository presentation, not additional runtime tests.

## Pre-Publish Checklist

- [x] Complete Round 5 independent code review by OpenAI ChatGPT.
- [x] Finalize the MIT copyright notice with the maintainer-approved name.
- [x] Replace GitHub account placeholders in both README files.
- [x] Complete basic real-machine sync and restore tests on CachyOS (see results above).
- [ ] Complete remaining live Drive-specific safety checks, including Trash readback and rejected object types, in disposable test folders.
- [ ] Maintainer final review for secrets and private information before publishing.
- [x] Complete final release package audit (see results above).
- [x] Run GitHub Actions CI successfully after pushing the repository (both runs recorded above).
- [x] Verify README presentation, Mermaid diagrams, license recognition and CI badge on GitHub.
- [ ] Confirm CI succeeds on the final release revision before publishing a release.
