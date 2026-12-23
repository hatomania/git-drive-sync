# git-drive-sync — Software Requirements Specification

[日本語版](REQUIREMENTS.ja.md)

- Specification revision: 1.0 (2026-12-23 JST)
- Baseline: [v0.1.0](https://github.com/hatomania/git-drive-sync/releases/tag/v0.1.0), commit `9b76072a8507a50e430a24b0244122222edfb6f3` (Review 5 implementation)
- Status: consolidated public requirements for the released mirror mode; future work is explicitly separated in §8.

## 1. Purpose and scope

git-drive-sync bridges a local Git working repository and cloud-based AI assistants. It shall upload the repository's selected working-tree contents and Git metadata safely, efficiently and reliably to a dedicated cloud directory, so an authorized AI assistant can inspect development work without repeatedly receiving pasted source code. Typical uses include reviewing changes since the last commit, reviewing staged changes, proposing implementation steps, suggesting commit messages and evaluating coding style.

The local repository is the sole source of truth. Synchronization is explicitly initiated by the maintainer, is one-way, and includes uncommitted work. It is not equivalent to `git push`, a Git hosting service, a two-way synchronization service or a complete filesystem backup. The utility does not call an AI service or require an AI API key. The assistant's ability to access and reconstruct cloud files depends on its permissions and tools.

### 1.1 Interpretation

- **MUST / SHALL** specifies a binding requirement for the v0.1.0 baseline. Implementation and test evidence are assessed separately in §§6–7; a requirement is not a claim of exhaustive verification.
- **SHOULD** specifies a recommended practice. **Future** requirements in §8 are proposals, not features of v0.1.0.
- Later accepted safety requirements in Reviews 2–5 supersede conflicting initial instructions. Review 6's archive proposal does not supersede the released mirror specification.
- Both language editions use identical requirement IDs and intent; changes should update both. This specification consolidates historical decisions rather than reproducing agent task instructions or internal workspaces.

## 2. Functional requirements

| ID | Requirement |
| --- | --- |
| FR-01 | The CLI shall accept `git-drive-sync [OPTIONS] SOURCE DESTINATION`. SOURCE shall be an ordinary local Git repository root (including before its first commit), accepting absolute/relative paths, `.` and home expansion. A subdirectory shall not be silently replaced with the repository root. |
| FR-02 | Provide `-h/--help`, `-n/--dry-run`, `-v/--verbose` and `--version`. Help and version shall work without Git or rclone being installed. No option shall bypass approval. |
| FR-03 | Include all existing tracked files (even if ignored), non-ignored untracked files, and supported regular files under `.git`. Respect Git's per-directory exclude rules, `.git/info/exclude` and global excludes for untracked files. Use Git itself to interpret exclusions (e.g. `git ls-files --cached --others --exclude-standard -z`), not a custom ignore parser. Omit actually absent tracked files; do not mistake unreadable or uninspectable files for absent files. |
| FR-04 | Preserve the current working-tree bytes independently from the index and object database so commits, refs, branches, history, staged changes, and unstaged differences can be recovered. Include existing essential empty Git directories: `.git/objects`, `.git/objects/info`, `.git/objects/pack`, `.git/refs`, `.git/refs/heads`, and `.git/refs/tags`. Arbitrary empty directories are not guaranteed. |
| FR-05 | Destination shall be a dedicated, pre-existing Google Drive directory referenced through a configured rclone remote of backend type `drive`, or a safe direct local directory for testing (which may be initially absent). Every Drive path component shall be verifiable. Other remote backends, including aliases/wrappers, are unsupported in v0.1.0. A missing Drive folder shall be rejected; the user must create it separately. |
| FR-06 | Mirror the snapshot: add missing files, overwrite changed files (including same-size content changes), remove destination-only files and directories, and avoid retransferring unchanged content where rclone determines it identical. Files excluded from the snapshot are not preserved merely because they already exist at the destination. Do not update the source in the opposite direction. |
| FR-07 | Every invocation performing a real synchronization shall preview the same snapshot, target and comparison rules before transferring. Display source (absolute path per original requirement; see G-01), destination, mode, Git inclusion/exclusion policy, progress, new/updated/deleted file counts and deleted directory counts, and deletion paths or reviewable raw logs. Do not fabricate counts. |
| FR-08 | Dry-run shall perform validation, collection, temporary snapshot and preview without creating, updating or deleting synchronized files or directories at either endpoint, or asking for write approval. Automatic rclone authentication housekeeping is not a synchronized-file change. |
| FR-09 | For actual sync, require an interactive affirmative response (`y` or `yes`, case-insensitive); default No. Warn of destination-only deletion and residual concurrent-change risk. Refuse unattended approval, refusal, EOF or interruption. Recheck destination safety and state after approval; do not silently accept a changed destination. |
| FR-10 | Verify destination contents after transfer against the snapshot manifest before reporting success. Failure, partial update or unsuccessful cleanup shall not be presented as successful synchronization. A later valid sync should repair incomplete or divergent destination state; atomic rollback is not promised. |
| FR-11 | Report English progress and actionable errors, normally on stderr for errors. Distinguish exit codes defined in §5. Verbose output shall assist diagnosis without intentionally disclosing credentials. |
| FR-12 | Enable reconstruction from a complete readable destination into a fresh local directory (including essential `.git` directories). The reconstructed repository shall allow ordinary Git inspection of commit history, branches, index, and working-tree differences, subject to the documented metadata and environment limitations. This is a use case, not a restore subcommand or a guarantee of compatibility with every cloud AI assistant. |

## 3. Safety and integrity requirements

| ID | Requirement |
| --- | --- |
| SR-01 | Never intentionally modify, delete, stage or commit source repository data. Use read-only Git inspection without optional index locks and prevent environment redirection of Git repository/index/object paths. Normal filesystem access-time changes are not excluded. |
| SR-02 | Reject invalid or unsupported source layouts (bare repositories, linked worktrees or external Git directories, submodules/gitlinks, nested repositories, external object stores/alternates), staged symlinks, symbolic links and special files encountered in selected paths or Git metadata. Do not follow them outside the repository. Propagate collection and traversal errors, including Git listing diagnostics even if the exit code is zero. |
| SR-03 | Reject unsafe destination syntax, unregistered remotes, filesystem or remote roots, unverified/ambiguous paths, source/destination overlap in either direction, and indirect aliases that evade source isolation. Reject symlinks and multiply linked files in the inspected local destination, unsafe mount/bind aliases and unprovable isolation. Validate temporary-directory location before creating any temporary data. |
| SR-04 | Create a private temporary snapshot (directory mode 0700) outside the source and destination. Copy regular files, not source-hardlink replicas; use safe path traversal and opens that do not follow links or block on unexpected special files. Detect locks, changes to the selected set and file identity/size/mtime changes as far as practicable. Abort on detected inconsistency. Users must pause editing and Git operations while taking a snapshot; no atomic snapshot is promised. |
| SR-05 | Use a known common checksum, never silently fall back to size-only comparison. For Drive use MD5; for local targets select a supported common hash (MD5, SHA-1, SHA-256 or CRC32). Compare local manifest with rclone's snapshot view, require complete path/hash inventories, and use matching checksum rules for preview and synchronization. Checksums detect data differences; this is not cryptographic authentication against a hostile endpoint. |
| SR-06 | Drive validation shall check path components and identities, including ancestor and target folder IDs, and inspect recursive contents without hiding unsafe object types. Reject shortcuts (including dangling ones), Google Workspace-native/non-exportable objects, duplicate names or IDs, ambiguous identities, file/directory collisions and paths that collide under relevant backend normalization. Reject unverifiable or missing hashes. Require compatible rclone Drive flags and visibility; a user must configure sufficient Drive permissions, which the program cannot fully prove. |
| SR-07 | Use `rclone sync` with `--checksum --delete-after --create-empty-src-dirs` and matching preview flags. Drive deletion shall use Trash (`--drive-use-trash=true`), not permanent deletion or Trash emptying. Do not auto-deduplicate or rewrite unsafe objects. The implementation's specified Trash behavior is not yet confirmed by a live Trash readback. |
| SR-08 | Cross-check preview deletion targets against the initial inventory. Refuse actual synchronization on failed or unrecognized preview output. After approval revalidate destination identity and compare its exact pre/post-approval inventory (paths, directories, hashes and Drive IDs as applicable); invalidate approval on differences. No atomic exclusion of external changes after revalidation is guaranteed. |
| SR-09 | Post-transfer verification shall compare the expected and observed file sets, directory sets and file hashes, not just the rclone exit code. Fail closed on missing/unexpected files or directories, mismatched hashes, unverifiable inventory, or transfer errors. |
| SR-10 | Clean up the temporary snapshot on normal, cancelled and handled failure paths. Report cleanup failure and avoid success claims. Handle Ctrl+C/SIGINT and SIGTERM; forced termination, power loss and unrecoverable OS failure may leave temporary data. A transfer interruption may leave partially updated destination contents. |
| SR-11 | Execute Git and rclone with argument arrays, not shell evaluation. Safely handle option-like paths, path traversal, duplicate paths and NUL-delimited Git output. Support Japanese/Unicode and spaces; handle newline names without ambiguity or reject when a backend cannot represent or verify them. |
| SR-12 | Do not directly read, parse or modify rclone configuration/credentials; rely on rclone. Reject rclone environment overrides except `RCLONE_CONFIG`, `RCLONE_CONFIG_PASS` and `RCLONE_PASSWORD_COMMAND`. Do not intentionally print authentication tokens or secrets; sanitize supported error output. This is not a general secret detector or a guarantee against all possible sensitive logs. |
| SR-13 | Warn users in the CLI and documentation to use a private, dedicated destination and inspect sensitive material before synchronization. Git history, index objects, stashes, hooks, URLs, email addresses and previously staged or committed secrets may be transferred even if currently ignored. Restrict AI sharing to authorized access. The tool shall not claim that `.gitignore` removes secrets from history. |
| SR-14 | Explicitly document non-atomicity, potential partial updates, supported object types, and limitations of cloud metadata fidelity (executable bit, owner, ACL, extended attributes, timestamps, etc.). No hostile same-user process, arbitrary mount configuration or malicious endpoint can be assumed safe. |

## 4. Non-functional and distribution requirements

| ID | Requirement |
| --- | --- |
| NFR-01 | Target Linux, including Arch Linux/CachyOS and Ubuntu; use Python 3.10+ standard library, with external Git and rclone commands. Distribute a single executable Python CLI named `git-drive-sync` with no mandatory third-party Python package. Check dependencies and required capabilities; do not install dependencies or configure authentication automatically. No fixed minimum rclone version is asserted without evidence. |
| NFR-02 | Keep the workflow manual and configuration-light; use the user's existing rclone remote. Prefer dependable validation and integrity to speed at the expense of safety. No absolute transfer or AI acquisition latency is guaranteed. |
| NFR-03 | Maintain English CLI output and code comments, English and Japanese README documentation, MIT license, CHANGELOG, CONTRIBUTING, TEST_REPORT, reproducible tests and CI. Document how to install/use the CLI, supported environments, risks, limitations, exit codes and recovery/verification. |
| NFR-04 | Maintain automated unit, real local Git/rclone integration and safety regression tests, distinguishing mocks from live tests. CI shall exercise Ubuntu with Python 3.10, 3.12 and 3.14 for the release baseline. Test reports shall record commands, versions, outcomes, failures, skips, untested items and significant deviations without treating untested scenarios as passed. |
| NFR-05 | Disclose AI contributions accurately: ChatGPT assisted requirements/design and independent assessment, Gemini Task implemented and tested the candidate, and the maintainer performed real-machine checks and is responsible for publication and maintenance. Do not invent exact model versions or claim independent real-Drive testing that was not performed. |
| NFR-06 | Changes to the released behavior shall have traceable requirements, regression tests and updated bilingual documentation. Release versions and source revisions shall remain identifiable. Do not silently reinterpret an experimental proposal as already released. |

## 5. CLI contract and operating procedure

```sh
git-drive-sync --version
git-drive-sync -n ~/Projects/MyApp gdrive:Projects/MyApp
git-drive-sync ~/Projects/MyApp gdrive:Projects/MyApp
```

The Drive folder must already exist. Choose a directory exclusively for this mirror; files stored there independently may be removed. Set up Git and rclone separately with adequate Drive access. For local integration tests use an isolated, safe local directory instead.

Normal sequence: parse arguments → validate dependencies, source, destination and destination inventory → collect files and snapshot → hash/manifest validation → preview → interactive approval (unless dry-run) → revalidation → transfer → post-transfer verification → cleanup → result. The source is not reread as a transfer source after approval.

| Exit code | Meaning |
| --- | --- |
| 0 | Successful synchronization or completed dry-run; help/version also exit successfully. |
| 1 | Runtime, snapshot, transfer, verification or cleanup error as applicable. |
| 2 | Invalid CLI arguments. |
| 3 | Missing dependency. |
| 4 | Input, safety, access or other validation failure. |
| 130 | User cancellation or handled interruption. |

Exit code alone does not establish that a destination has not been partly changed when a real transfer has started.

For authorized review, acquire the entire mirror (including hidden paths and essential empty directories) to a fresh private directory, e.g. with `rclone copy --create-empty-src-dirs`. Inspect with `git fsck --full`, `git log`, `git branch`, `git status`, `git diff --cached` and `git diff`. A cloud assistant must have the required file access and Git execution capability; do not equate a Drive folder with a Git server. Do not execute untrusted hooks, build scripts or programs simply to inspect a repository.

## 6. Acceptance criteria and evidence

Tests must use disposable destinations; exercise ordinary and adverse cases, retain relevant source file content manifests before and after, and distinguish real services from mocks.

| ID | Acceptance criterion | Baseline evidence and limit |
| --- | --- | --- |
| V-01 | FR-01–04, SR-01–02: preserve source contents, Git ignores, tracked ignored files, modifications, deleted files, Unicode names, separately staged and unstaged content, and Git recoverability. | Automated tests, local real Git/rclone and maintainer's live Drive sync/restore passed in tested cases; source SHA-256 file manifests matched. Not a full metadata comparison. |
| V-02 | FR-05–06, SR-05–07, SR-09: add/update/delete, repair missing and same-size modified destination content, remove extra dirs, allow unchanged rerun, verify hashes and essential dirs. | Automated/local and live basic Drive cases passed; real Android repository cleanup and zero-change preview afterward recorded. Live Trash readback not established. |
| V-03 | FR-07–09, SR-08: preview before writing, dry-run immutability, default No, interruption and noninteractive refusal; reject destination drift. | Automated/local cases and live dry-run/cancellation verified; drift checks tested under simulated/local conditions, not an atomicity guarantee. |
| V-04 | SR-02–04, SR-06, SR-11–12: reject invalid sources/destinations, links, unsupported backends/objects, collisions, environment override and collection failures. | Automated safety regressions and some real local/Drive cases (invalid source/missing Drive target); full live Drive-specific adverse cases remain unverified. |
| V-05 | FR-10–11, SR-09–10: fail on errors, interrupted transfers or cleanup failures, avoid false success, allow repair. | Automated/local cases and approval-stage cancellation; actual network drop, disk exhaustion, SIGKILL and all race conditions not verified. |
| V-06 | FR-12: restore and inspect Git objects, refs, index, staged/unstaged state and current source; measure AI-side acquisition/analysis separately. | Maintainer restored a test repository with successful `git fsck --full` and correct staged/working content; a specific cloud-assisted reconstruction was exercised during evaluation. Not a guarantee for all assistants, file modes or latency. |
| V-07 | NFR-01–06: documentation and package consistency, dependency/version behavior, automated tests and CI. | 64/64 tests passed in Review 5 report and release-package audit; release CI succeeded on three Python matrix versions. No independent per-job case counts claimed. |

The maintainers should run the remaining safety checks in disposable Drive folders before relying on this tool in new environments. In particular, live shortcut/duplicate/native object rejection, Trash readback, concurrent changes and transfer interruption, filesystem race conditions (including FIFO swaps), and all filename/permission cases have not been established by the available evidence. Local/mocked safeguards do not prove all Drive API behavior.

## 7. Baseline reconciliation and traceability

The original development instructions and revisions 02–06, the per-generation test reports, Review 5 archive and public release were compared. Independent assessment findings were recovered from the succeeding instructions and the release test report. Separate standalone copies of every independent assessment were not located among the inspected submission artifacts; the traceability below relies on the available recorded findings.

| Source | Requirements retained or superseded |
| --- | --- |
| Initial instructions (01), initial test report (31 tests) | FR-01–12, SR-01–14 and NFR-01–05 originate here; broad backend concept narrowed by later safety reviews. |
| Instructions 02, Review 2 report (39 tests), BUG-001–006 | Strengthened path and snapshot safety, checksums, preview and destination checks; FR-04/05, SR-01–04, SR-11–12. |
| Instructions 03, Review 3 report (47 tests), BUG-007–012 | Allowlist of Drive/direct local only; object/hash and safety checks; FR-05/07/10, SR-03/05/08–10/12. |
| Instructions 04, Review 4 report (57 tests), BUG-013–018 | Strengthened identity, exact inventory, snapshot/verification and mount isolation; SR-03–09. |
| Instructions 05, Review 5 report (64 tests), BUG-019–021 | Fail closed on collection errors, safe initial local destination, full Drive visibility and existing target/ancestor ID checks; FR-03/05, SR-02/03/06/08. |
| Instructions 06, Review 6 report | Archive/both-mode proposal and historical Review 5 acceptance; §8 only. Review 6 is not the release baseline. |
| Public v0.1.0 | Review 5 CLI and all six test files are byte-identical to the inspected Review 5 ZIP. Release documentation and CI differ; the application code was unchanged. |

Baseline references: [source at v0.1.0](https://github.com/hatomania/git-drive-sync/tree/v0.1.0), [README](https://github.com/hatomania/git-drive-sync/blob/v0.1.0/README.md), [TEST_REPORT](https://github.com/hatomania/git-drive-sync/blob/v0.1.0/TEST_REPORT.md), [CI](https://github.com/hatomania/git-drive-sync/actions/runs/51252479832).

The inspected CLI's SHA-256 is `f68251e8fce874c97a1cf98ac5468ffffc8fa3488254ede27cf4155ba54eb20a`. The original Review 5 ZIP and publication-preparation ZIP are distinct artifacts; neither is the later GitHub-generated source archive. Test counts above refer to the respective recorded automated suites, not all possible scenarios.

### 7.1 Known deviations and interpretation limits

| ID | Requirement | Observation and disposition |
| --- | --- | --- |
| G-01 | FR-07 | The initial instruction requires an absolute source path in the preview header. v0.1.0 prints the original argument (e.g. `.`) before resolving it internally. Retain the requirement; normalize the displayed validated path in a future change. Do not mark the display requirement fully met. |
| G-02 | FR-07/08, SR-08 | Unrecognized rclone preview output produces unknown counts/raw logs where applicable. A standalone dry-run may exit 0 after successful cleanup; a real invocation refuses that preview. A zero dry-run exit is not evidence that actual sync would be approved or that its plan is fully understood. |
| G-03 | SR-13 | Sensitive-data warning is present in help/README. The actual approval prompt warns about deletion and concurrent changes, but does not repeat the sensitive-data warning. Repeating it immediately before approval is proposed for a future version, not a claim about v0.1.0. |
| G-04 | FR-04/SR-14 | The general wording “entire .git” is qualified by supported regular files and the essential empty directories listed in FR-04, not all filesystem metadata or arbitrary empty dirs. No automatic cross-backend generalization. |

## 8. Future direction — not implemented or accepted in v0.1.0

Review 6 requests an archive-based alternative to reduce per-file access overhead for cloud AI assistants. A manually created archive was much faster to acquire in one experiment even though it contained extra data; the compared inputs were different, so this is motivation rather than a controlled performance guarantee. The experimental implementation is not the released application, and must undergo separate safety review and real-machine acceptance.

| ID | Proposed requirement | Acceptance intent |
| --- | --- | --- |
| FUT-01 | Add opt-in `--archive` and `--both --archive-destination DEST`; retain the existing default mirror behavior. | CLI rejects incompatible options; all existing mirror regressions pass. |
| FUT-02 | Separate, dedicated archive and mirror destinations with no overlap or alias. Archive-only mode owns just the expected named archive, not arbitrary destination files. | Reject unexpected objects, unsafe paths and overlap before writes; no mirror deletion of an archive. |
| FUT-03 | Produce a deterministic `<repository-name>.tar.gz` from the same validated snapshot; use safe relative member names, include Git data and required empty directories, preserve ordinary permission bits (0o777, including executable bits), and exclude unsupported members and privileged metadata; no extra root directory. Stream creation and read back member type/path/content/mode and necessary directories against the manifest before approval. | Verify archive members, content hashes, structure, reproducibility and safe reconstruction; identical path/content/mode/structure yields identical bytes within the same implementation and environment; normalize tar ownership/timestamps and gzip headers. Cross-version compression identity is not promised. |
| FUT-04 | Use a common checksum to plan create/update/no-change of the one archive; no unnecessary upload if identical, no deletion of unrelated objects, verify uploaded content. Use `rclone copyto` for archive transfer, not folder mirroring; never delete the old archive before transfer. Whole-archive transfer only, not internal deltas. Verify name, type, hash, size, inventory and ID as applicable. | Repair corrupt/missing archives; reject ambiguity and failed integrity checks. Independently test encoded names and backend path handling. |
| FUT-05 | Both mode shall use one validated snapshot and one informed approval for both destinations; validate both first, revalidate after approval, run mirror then archive with separate verification/results, revalidating the archive destination immediately before starting it. Do not start the archive if mirror transfer or verification fails. | Explicitly report per-mode completion/failure; not a transaction or rollback guarantee. |
| FUT-06 | Repeat archive and mirror safety tests, live Drive acceptance, and realistic measurement of transfer, acquisition, extraction and Git inspection. | Report file count, bytes, environment, durations, and limitations; do not promise a particular speedup. |
| FUT-07 | Address G-01 and improve approval-time sensitivity warnings. Show each mode, archive target, file count, original/compressed bytes, checksum, Create/Update/Unchanged action and expected transferred bytes; no invented values. Preserve dry-run immutability, approval and cleanup rules in all modes. | Validate displayed canonical source paths and warning placement without weakening safeguards. |
| FUT-08 | Consider additional cloud backends only with backend-specific safety, identity, visibility, hash and deletion verification. | Explicit allowlist extension and independent acceptance; no generic rclone support claim. |

Other initial out-of-scope items remain out of scope unless explicitly approved: GUI, daemon, scheduled/automatic or bidirectional sync, independent authentication, project configuration files, automatic secret scanning, versioned backup, persistent synchronization history, complete transactions/rollback, unsupported Git layouts and links, package-registry/Docker distribution and automatic releases.

## 9. Maintenance

These requirements describe the reviewed v0.1.0 baseline and separately labeled proposals. Changes should be reviewed alongside the implementation, test evidence and documentation. Keep historical development prompts and detailed third-party review records as provenance; do not confuse them with the current normative specification. Do not include private submission links, local user paths, credentials or private repository data in public requirements.
