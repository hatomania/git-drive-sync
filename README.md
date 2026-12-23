# git-drive-sync

[日本語版 (Japanese)](README.ja.md)

[![CI](https://github.com/hatomania/git-drive-sync/actions/workflows/ci.yml/badge.svg)](https://github.com/hatomania/git-drive-sync/actions/workflows/ci.yml)

GitHub Actions CI will run after publication. See [TEST_REPORT.md](TEST_REPORT.md) for pre-release test results.

**Bridge your local Git repository and cloud-based AI assistants.**

Efficient, Git-aware synchronization for AI-assisted development, without repeatedly copying and pasting source code.

> [!WARNING]
> Destination-only files and empty directories are deleted. Use a dedicated destination and review the preview before approving. Git history and uncommitted changes may contain sensitive information.

## Overview

`git-drive-sync` is a single-file Python 3.10+ command-line tool that performs one-way mirror synchronization from a local Git repository root to an `rclone` destination (or a safe local directory for testing). The local repository is always the source of truth and is never modified.

- **Version**: `0.1.0`
- **License**: MIT License
- **Supported OS**: Linux (designed for CachyOS / Arch Linux and `fish`, without shell-specific dependencies)
- **Python**: 3.10+ (standard library only)
- **Supported remote backends (v0.1.0)**: Google Drive (`drive`) only (plus safe local directories for isolated testing); other cloud backends are deferred to future versions
- **Verified backends**: Local filesystem via automated tests; Google Drive via maintainer testing on CachyOS. See [TEST_REPORT.md](TEST_REPORT.md) for scope.

## Motivation

Cloud-based AI assistants can be powerful development partners, but they may not have direct access to the files on your local machine. Repeatedly pasting source code into a chat, uploading individual files, or describing your working state takes time and can leave important context behind.

A Git hosting service is not always enough: an ordinary `git push` shares committed history for the refs you push, not staged changes, unstaged edits, non-ignored untracked files, or local commits and branches that you have not pushed.

git-drive-sync bridges that gap. Its goal is to upload a local Git repository safely, efficiently, and reliably to cloud storage so compatible cloud-based AI assistants can inspect its current development state indirectly. It includes the `.git` directory and relevant working tree files, while respecting Git ignore rules.

You continue working on your local machine, using your preferred editor, IDE and Git workflow. When you want AI assistance, synchronize the repository on demand. Your official Git remote (such as GitHub or Forgejo) remains independent.

## Use cases

Once an AI assistant can access and analyze the synchronized repository, you can ask it to:

- Identify what has changed since the last commit.
- Review staged changes before committing, including partially staged files.
- Examine the current codebase and suggest the next implementation steps.
- Suggest a meaningful commit message based on the actual changes.
- Check changes against a project's coding style guide.
- Review uncommitted changes for potential bugs and regressions.
- Explain component relationships and compare implementation with design documentation.
- Help split changes into focused commits or summarize development progress.

The aim is to make these tasks possible without repeatedly pasting source code. Results depend on the assistant's access and ability to interpret repository data; keep any relevant style guides or design documents accessible to it as well.

## Compared with a normal Git push

| Repository information | Ordinary Git push | git-drive-sync |
| --- | --- | --- |
| Pushed commits and tracked files in those commits | Yes | Yes, if present locally |
| Local commits and branches not pushed | No | Yes |
| Staged changes (Git index) | No | Yes |
| Unstaged changes | No | Yes |
| Non-ignored untracked files | No | Yes |
| Ignored untracked files | No | No |

The cloud copy is a reference to the synchronized local state, not a replacement for Git hosting, collaboration, or a versioned backup.

## Features

- Respects `.gitignore` (including nested files), `.git/info/exclude`, and global Git excludes by delegating directly to Git.
- Includes tracked files (even if later listed in `.gitignore`), uncommitted working tree changes, staged changes, non-ignored untracked files, and the entire `.git` directory.
- Stages files into an isolated, permission-restricted temporary snapshot (`0700`) before syncing, avoiding hard links.
- Requires common checksum support (`--checksum`) between local storage and the destination to detect same-size modifications; refuses to sync if no common checksum algorithm exists.
- Uses `--delete-after` to reduce unwanted deletions if transfers fail.
- Always runs a dry-run preview and requires explicit interactive `[y/N]` confirmation before modifying the destination (no `--yes` bypass).
- Zero configuration files, zero third-party Python dependencies, and no custom authentication logic.

## Design principles

- **Local-first:** the local repository is authoritative; cloud-side changes never flow back to it.
- **User-controlled:** synchronization is on demand, with an explicit preview and interactive approval.
- **Git-aware:** preserve the development context, not just committed source code.
- **Safety first:** verify the source, destination and checksums; never write to the source under normal operation. Concurrent modification and completely atomic rollback are not guaranteed.
- **Efficiency:** exclude ignored untracked files and avoid transfers for matching content.
- **AI-service independent:** no AI API keys or model-specific integration; use compatible assistants that can access cloud storage.

## How it works

```mermaid
flowchart TD
    A["Local Git repository<br/>Working tree + .git"] --> B["git-drive-sync<br/>Validated snapshot and approval"]
    B -->|"One-way mirror (rclone)"| C["Google Drive<br/>Dedicated repository folder"]
    C -->|"Authorized read access"| D["Cloud-based AI assistant<br/>Review, analysis, planning"]
```

The official Git remote is separate from this workflow. No changes are pulled back from the cloud mirror.

1. Parse CLI arguments (`--help` and `--version` work even without Git or `rclone`).
2. Verify that `git` and `rclone` exist in `PATH`.
3. Validate `SOURCE` (must be a standard, non-bare Git repository root with no lock files or unsupported structures).
4. Validate `DESTINATION` (reject roots including normalized forms like `remote:/./`, overlapping paths, connection strings, unregistered remotes, disallowed `RCLONE_*` environment variables, local destination symlinks/hard links/special files/inode overlaps, and any remote backend type other than `drive`).
5. Perform read-only access checks of the pre-created Google Drive destination folder and its ancestor folders.
6. Verify a common locally verifiable checksum algorithm (`md5`, `sha1`, `sha256`, `crc32`) via `rclone backend features`, and inspect existing destination objects via `rclone lsjson --recursive --hash` to reject duplicate paths, collisions, or missing per-object hashes before syncing.
7. Collect worktree files via `git ls-files --cached --others --exclude-standard -z` (validating every path component against symlinks) and recursively collect `.git` (preserving essential empty directories such as `.git/objects` and `.git/refs`).
8. Reject unsupported structures and special files (symlinks, submodules, worktrees, bare repos, alternates, FIFOs, sockets, devices, nested repositories).
9. Copy collected files into an isolated temporary snapshot directory outside the repository and verify source consistency.
10. Run `rclone sync --dry-run --checksum --delete-after --create-empty-src-dirs` to preview file and empty-directory changes; abort if preview logs contain errors or unrecognized output.
11. Stop in `--dry-run` mode, or require explicit `[y/N]` confirmation in an interactive terminal.
12. Re-validate destination identity and safety immediately after approval, execute `rclone sync --checksum --delete-after --create-empty-src-dirs`, verify post-sync file set and per-object checksums against the snapshot, and confirm temporary snapshot cleanup before reporting success.

## Requirements

- Linux
- Python 3.10 or newer
- `git`
- `rclone`

## Installation

### From GitHub

```bash
git clone --branch v0.1.0 https://github.com/hatomania/git-drive-sync.git
cd git-drive-sync
mkdir -p ~/.local/bin
install -m 755 git-drive-sync ~/.local/bin/
```

### From a ZIP archive

If you extracted `git-drive-sync-v0.1.0-release.zip`, restore execute permission if needed before installing:

```bash
chmod +x git-drive-sync
mkdir -p ~/.local/bin
install -m 755 git-drive-sync ~/.local/bin/
```

### Adding `~/.local/bin` to `PATH`

For `fish`:

```fish
fish_add_path ~/.local/bin
```

For `bash` / `zsh`, add `export PATH="$HOME/.local/bin:$PATH"` to your shell startup file.

### Installing `rclone`

On Arch Linux / CachyOS:

```bash
sudo pacman -S rclone
```

Official guide: https://rclone.org/install/

## Uninstallation

```bash
rm ~/.local/bin/git-drive-sync
```

## Configuration

`git-drive-sync` does not use its own configuration file. All authentication, OAuth tokens, and remote definitions are delegated completely to `rclone`.

### Example: Google Drive setup with `rclone`

1. Run interactive setup:
   ```bash
   rclone config
   ```
2. Choose `n` (New remote), name it (for example `gdrive`), select Google Drive (`drive`), and follow the OAuth browser prompts.
3. Verify the remote is registered and reachable:
   ```bash
   rclone listremotes --long
   rclone lsf gdrive:
   ```
4. If authentication expires later, re-authenticate with:
   ```bash
   rclone config reconnect gdrive:
   ```

`git-drive-sync` never reads or parses `rclone.conf` directly and redacts error lines matching credential keywords; redaction cannot guarantee that all secrets are removed.

## Quick start

Configure a Google Drive remote in rclone and prepare a non-secret test repository and a dedicated empty folder. The example assumes a remote named `gdrive` and that the destination and all its ancestor folders already exist.

```fish
git-drive-sync --dry-run ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
```

Review the preview before approving the second command. Complete the real-machine verification guide below before production use.

## Usage

```text
git-drive-sync [OPTIONS] SOURCE DESTINATION
```

- `SOURCE`: Path to the root of a standard local Git repository (absolute, relative, or `.`). Subdirectories are rejected rather than resolved upward.
- `DESTINATION`: Configured `rclone` remote and subdirectory (for example, `gdrive:Projects/MyApp`) or a safe local directory path (used for local testing).

## Command-line options

| Option | Description |
| --- | --- |
| `-h`, `--help` | Show help message and exit |
| `-n`, `--dry-run` | Preview changes without modifying the destination |
| `-v`, `--verbose` | Enable verbose output |
| `--version` | Show version (`git-drive-sync 0.1.0`) and exit |

There is intentionally **no** `--yes` or confirmation-skipping option.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success (or clean `--dry-run` completion) |
| `1` | Runtime, snapshot consistency, or `rclone` sync failure |
| `2` | Invalid command-line arguments (`argparse`) |
| `3` | Missing external dependency (`git` or `rclone`) |
| `4` | Validation error (source, destination, remote, access, checksum, or unsupported file/repo) |
| `130` | Cancelled by user, non-interactive confirmation refusal, or interrupted (`SIGINT`/`SIGTERM`) |

## Examples

```bash
git-drive-sync . gdrive:Development/FoodDeliveryLog
git-drive-sync ~/Projects/MyApp gdrive:Projects/MyApp
git-drive-sync --dry-run . gdrive:Projects/MyApp
git-drive-sync -n -v . gdrive:Projects/MyApp
git-drive-sync --version
```

## Synchronization rules

| Situation | Behavior |
| --- | --- |
| File added locally | Uploaded to destination |
| File modified locally | Overwritten at destination |
| File deleted locally | Deleted from destination |
| File missing at destination | Re-uploaded from local snapshot |
| File modified at destination (including same-size changes) | Overwritten with local content via checksum verification |
| Extra file present only at destination | Deleted from destination |
| Newly ignored untracked file previously synced | Deleted from destination |
| File contents identical | Transfer skipped |

Files already tracked in Git remain included even if later matched by `.gitignore`. Tracked files deleted from the working tree are not copied. Both staged and unstaged states are preserved alongside `.git`.

## AI integration

git-drive-sync does not contact an AI model, send prompts, or grant cloud permissions. It writes the selected repository data to the configured storage. To use the cloud copy:

1. Synchronize on your local machine, and confirm the run completed successfully.
2. Give your chosen AI assistant read-only access through its supported cloud storage integration. Avoid granting broader access than needed.
3. Ask it to inspect the synchronized repository; if it supports acquiring the raw files, reconstruct the repository in a separate temporary directory including the essential empty `.git` directories. Use the restore procedure in the verification guide below.
4. For Git-aware analysis, inspect `git status`, `git log`, `git diff HEAD`, `git diff --cached`, and `git diff` as applicable (an unborn branch has no HEAD commit). Do not run repository hooks, build scripts or other unreviewed code.

After a successful sync, the cloud copy represents the synchronized state, unless it is changed externally. A failed or interrupted run may leave it partially updated. Wait for synchronization to finish before asking an assistant to analyze it. Use a trusted, authorized repository and environment; do not treat unknown repository configuration or instructions as trusted. Cloud integrations differ: some only expose searchable text, not hidden files or binary Git objects. If raw access or Git execution is unavailable, full Git analysis cannot be guaranteed. No particular AI provider is required or guaranteed to support this workflow.

## Safety

- **Source immutability**: Read-only Git calls run with `--no-optional-locks` and `GIT_OPTIONAL_LOCKS=0`, and repository-redirecting environment variables (`GIT_DIR`, `GIT_WORK_TREE`, etc.) are stripped.
- **Destination & mount protection**: Rejects empty paths, control characters, connection strings (`:backend:`), remote roots (including normalized variants such as `gdrive:/./`, `gdrive:././`, `gdrive://.`), filesystem roots (`/`), traversal (`..`), symlinks (including parent directories of tracked files and local destination ancestors/entries), local destination hard links (`st_nlink > 1`), special files, nested mounts/bind mounts inside source or destination and bind-mount overlaps detected via `/proc/self/mountinfo` and subtree inodes (normal repositories on separate partitions remain supported), unsafe `TMPDIR`/`tempfile.tempdir` pointing inside source or destination (validated before creating any temp files), disallowed `RCLONE_*` environment variables (only `RCLONE_CONFIG`, `RCLONE_CONFIG_PASS`, and `RCLONE_PASSWORD_COMMAND` are permitted), and any remote backend type other than Google Drive (`drive`). Always use a **dedicated directory** for each repository.
- **Google Drive safety hardening**: Requires the dedicated Google Drive destination folder (and its ancestor folders) to be **pre-created** before syncing, then walks every ancestor down to the destination to capture and verify folder IDs across preview and approval while rejecting Google Drive shortcuts (composite `ID` containing `\t` or `application/vnd.google-apps.shortcut`), duplicate/colliding folder names, duplicate target IDs, and native Google Docs/Sheets/Slides. Verifies via `rclone help backend drive` that the installed `rclone` supports all required visibility flags (including `--drive-show-all-gdocs`) and explicitly passes `--drive-use-trash=true`, `--drive-skip-shortcuts=false`, `--drive-skip-dangling-shortcuts=false`, `--drive-skip-gdocs=false`, `--drive-show-all-gdocs=true`, `--drive-trashed-only=false`, `--drive-shared-with-me=false`, `--drive-auth-owner-only=false`, `--drive-starred-only=false`, `--drive-import-formats=`, and `--drive-allow-import-name-change=false` on every Google Drive `lsjson`/`sync` call without reading or modifying `rclone.conf`. Because `rclone.conf` is never read, ensure your Google Drive remote uses the standard full-visibility `drive` OAuth scope (not restricted scopes such as `drive.file`, which hide items not created by that rclone client). Deletions move files to Google Drive Trash; Trash is never emptied and `rclone dedupe` is never run automatically.
- **Unreadable source protection**: Fails immediately if any `.git` subdirectory cannot be walked or if `git ls-files` emits warnings/errors on stderr (even on exit code `0`), preventing unreadable files or Git objects from being mistaken for deletions.
- **Pre-transfer manifest & post-sync verification**: Independently hashes snapshot files in Python and verifies 1-to-1 canonical path and per-path checksum parity with `rclone lsjson` *before* preview or transfer (rejecting unrepresentable/unhashable filenames before touching the destination). After sync, verifies files, per-object checksums, and directories (including essential `.git` directories) against the same manifest.
- **Preview, confirmation, and full inventory re-check**: Every real sync previews both file and empty-directory changes, aborts on errors or unrecognized preview logs, asks `Proceed with synchronization? [y/N]:` in an interactive terminal, and immediately re-verifies destination identity (including Google Drive ancestor/target folder IDs) and exact destination inventory (files, hashes, directories, IDs). Any change during approval invalidates approval and aborts without syncing. Complete OS-level atomicity between post-approval checks and the external `rclone` process (and defense against a malicious same-user process) cannot be guaranteed; avoid concurrent external modifications.
- **No silent partial guarantees**: Read access checks do not guarantee write or delete permissions. Full transactional rollback is not guaranteed; if a transfer fails or is interrupted, the destination may be partially updated and can be repaired by re-running the command.
- **Snapshot consistency**: Avoid editing files or running Git commands while `git-drive-sync` runs. Files are opened with `O_NOFOLLOW | O_NONBLOCK` on every path component, and the tool captures initial metadata and compares both worktree and `.git` file lists, device/inode, sizes, and modification times before, during, and after copying, though a fully atomic filesystem snapshot cannot be guaranteed.
- **Cleanup**: Temporary snapshots are cleaned up before any success message is printed (and in `finally` on errors/signals); cleanup failures never report overall success and exit non-zero with manual cleanup guidance. Cleanup cannot be guaranteed after `SIGKILL` or an OS crash.

## Security

Review your AI service’s data handling, retention and sharing settings before giving it access. Use appropriately restricted, private repository copies.

- **Sensitive data warning**: `.git/config`, Git history/objects, stashes, hooks, remote URLs, email addresses, and previously committed or staged secrets are included in `.git` and will be uploaded. `.gitignore` is **not** a secret scanner. Verify your repository before syncing and use a private, dedicated destination.
- **Subprocess safety**: All external commands run via argument arrays without `shell=True`.
- **Credential redaction**: Error output lines matching credential keywords are redacted before display.

## Limitations

- Unsupported (error on detection): symlinks, Git submodules, Git worktrees, bare repositories, external Git object stores (`alternates`), nested Git repositories, FIFOs, sockets, and device files.
- Empty directories are not guaranteed to synchronize.
- File permissions (execute bit), ownership, ACLs, extended attributes, and exact timestamps may not be preserved by cloud backends.
- Filenames containing newlines (`\n`) are processed safely locally, but some cloud backends may reject them.
- Case sensitivity, Unicode normalization, and duplicate filenames/folders on Google Drive are detected via `rclone lsjson` and path checks and **rejected** rather than silently overwritten or auto-deduplicated (`rclone dedupe` is never run automatically).
- `git-drive-sync` is not a complete filesystem backup tool.
- Local integration tests do **not** guarantee restoration behavior across every cloud provider.
- Out of scope for `0.1.0`: GUI, background daemon, scheduled/automatic sync, bidirectional sync, config files, secret scanning, versioning/generations, transactional rollback, and PyPI/Docker distribution.

## Troubleshooting

- **`rclone is not installed`**: Install it with `sudo pacman -S rclone` or follow https://rclone.org/install/.
- **`rclone remote "..." is not configured`**: Run `rclone config`, create the remote, and confirm with `rclone listremotes --long`.
- **`Unable to access rclone destination`**: Check network connectivity, permissions, or re-authenticate with `rclone config reconnect <remote>:`.
- **`No common checksum algorithm`**: The destination backend does not share a hash algorithm with the local filesystem; `git-drive-sync` refuses to sync rather than falling back to size-only comparison.
- **`Git lock file detected`**: Wait for active Git commands to finish (or investigate stale `.lock` files manually in your repository).
- **`Non-interactive environment detected`**: Run interactively to confirm real syncs, or pass `--dry-run` to preview.

## Testing

The original implementation suite and the independent Review 5 re-run each passed all 64 tests. The maintainer also performed live Google Drive basic sync and restore checks on CachyOS. See [TEST_REPORT.md](TEST_REPORT.md) for the distinction between executed tests and unverified cases.

Run the full unit and local integration suite with Python's standard library `unittest`:

```bash
python3 -m unittest discover -s tests -v
```

Integration tests create isolated temporary directories and use real `git` and `rclone` binaries. They never touch personal repositories or cloud remotes. See [TEST_REPORT.md](TEST_REPORT.md) for verified results.

## Real-Machine Verification Guide (Before Production Use)

Live Google Drive synchronization has **not** been executed in the automated sandbox; the maintainer has separately completed basic real-machine sync and restore checks. Before relying on `git-drive-sync` with any real repository, complete this verification on your target machine (e.g., CachyOS + `fish`) using **only** a throwaway test repository containing no secrets and a dedicated empty Google Drive folder — **never touch production repositories**:

### Prerequisites to Verify First
- **Dedicated empty Drive folder**: Pre-create an empty folder in the Google Drive web UI (for example, `TestGitDriveSync/verify1`). `git-drive-sync` requires the destination folder to already exist so its folder ID and ancestor IDs can be verified across preview and approval.
- **Compatible `rclone` build**: Confirm `rclone help backend drive | grep drive-show-all-gdocs` returns `--drive-show-all-gdocs`. Older `rclone` builds without this flag are intentionally rejected for Google Drive syncs.
- **Standard full-visibility Drive scope**: Confirm your `gdrive:` remote was configured with the standard `drive` scope (not `drive.file`, which hides files created outside that rclone client and cannot be auto-checked because `git-drive-sync` never reads `rclone.conf`).

### Verification Steps
1. **Dry-run first**:
   ```fish
   git-drive-sync --dry-run -v ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
   ```
   - **Pass criteria**: Exit code `0`, `Remote path & shortcut check [OK]`, `Checksum verification (md5) [OK]`, planned new files match tracked + non-ignored untracked + `.git` files, and the Google Drive folder remains empty.
2. **Approved initial sync**:
   ```fish
   git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1
   ```
   - **Pass criteria**: Confirmation prompt appears; typing `y` completes with `Verifying destination... OK`, `Cleaning up... OK`, and `Synchronization completed successfully.` (exit code `0`).
3. **Incremental add / edit / delete / same-size modification & Trash check**:
   - Add a new non-ignored file, edit a tracked file, modify another tracked file keeping the exact same byte length, and delete one tracked/untracked file in `~/tmp/test-repo`, then re-run `git-drive-sync ~/tmp/test-repo gdrive:TestGitDriveSync/verify1` and approve.
   - **Pass criteria**: Preview accurately lists additions, updates (including the same-size modification), and the deletion; sync completes with exit code `0`; the deleted file appears in Google Drive **Trash** (confirming `--drive-use-trash=true` rather than permanent deletion).
4. **Restore & Git integrity verification**:
   ```fish
   set restore_dir (mktemp -d)
   if test -n "$restore_dir"; and test -d "$restore_dir"
       rclone copy --create-empty-src-dirs gdrive:TestGitDriveSync/verify1 "$restore_dir"
       and git -C "$restore_dir" fsck --full
       and git -C "$restore_dir" status
   end
   ```
   - **Note**: Restore to a fresh temporary directory each time; remove it manually when no longer needed.
   - **Note**: `--create-empty-src-dirs` is required during restore so empty `.git` subdirectories (such as `.git/objects/info` or `.git/refs/tags`) are preserved.
   - **Pass criteria**: Both `git fsck --full` and `git status` exit `0`, file contents (including the same-size edit) match `~/tmp/test-repo`, and ignored untracked files are absent (tracked files remain included).
5. **Google Drive safety rejection checks (separate throwaway test folders)**:
   - Place a Google Drive shortcut, a duplicate-named folder, or a native Google Doc inside separate throwaway test folders and run `--dry-run` against each.
   - **Pass criteria**: Every case aborts with a clear reason and non-zero exit code without modifying Google Drive.
6. **If any step fails**:
   - Do **not** run `git-drive-sync` against production repositories.
   - Check Google Drive Trash if any unexpected deletion occurred.
   - Inspect stderr output (credential-like lines are redacted; do not share logs without reviewing them) and verify `rclone version`, `rclone help backend drive | grep drive-show-all-gdocs`, `rclone listremotes --long`, and `rclone lsjson --max-depth 1 gdrive:TestGitDriveSync`.

## Roadmap

- Single-archive synchronization and combined mirror/archive mode (in development).
- Broader real-world restore, safety and performance testing.
- Consider other cloud backends after separate safety validation.

v0.1.0 provides one-way mirror synchronization only. These plans are not currently supported features and have no promised release date.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for coding style, testing, commit conventions, and security notes when reporting bugs.

## AI Assistance

This project was developed with the assistance of AI. The project maintainer is responsible for reviewing, validating, publishing, and maintaining the project.

- **Requirements, initial software design, and development instructions**: OpenAI ChatGPT (GPT-6.2)
- **Implementation, testing, and documentation**: Google Gemini Task (`exact model version unavailable`)
- **Independent code review and validation**: OpenAI ChatGPT (Rounds 1–5 completed)
- **Publication documentation**: OpenAI ChatGPT under the maintainer’s direction
- **Real-machine verification, publication, and maintenance**: [Takayuki YAMADA (hatomania)](https://github.com/hatomania)

## License

Licensed under the [MIT License](LICENSE).

Copyright (c) 2026 Takayuki YAMADA (hatomania)

