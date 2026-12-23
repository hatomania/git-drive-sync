# Contributing to git-drive-sync

Thank you for your interest in contributing to `git-drive-sync`.

## Development Environment

- **OS**: Linux (tested on Debian 12/13 and maintainer’s CachyOS; other Linux environments should be verified)
- **Python**: 3.10 or newer (standard library only; no external Python dependencies)
- **External tools**: `git`, `rclone`

## Coding Guidelines

- Follow **PEP 8**, use type hints (`from __future__ import annotations`), clear docstrings, and concise English comments.
- Keep the design simple (**KISS**): `git-drive-sync` is intentionally a single-file CLI with zero configuration files and zero third-party Python packages.
- Never shell out with `shell=True`. Always pass argument lists to `subprocess.run`.
- Never read or parse `rclone.conf` directly, and never log credentials, tokens, or secrets.
- Always treat the local Git repository as immutable.

## Testing

Run the full unit and local integration test suite using the standard library `unittest` runner:

```bash
python3 -m unittest discover -s tests -v
```

Never use real personal repositories or live cloud storage remotes in automated tests. If new cloud behavior needs live testing, use a dedicated disposable repository and destination containing no secrets.

Keep README.md and README.ja.md aligned when changing requirements, flags, safety behavior, or examples.

## Pull Requests and Commit Messages

- Keep pull requests focused and minimal.
- Use [Conventional Commits](https://www.conventionalcommits.org/) (for example: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`).
- For any change affecting path validation, deletion behavior, checksums, snapshot handling, or subprocess execution, explain the safety impact and add regression tests.

## Reporting Bugs and Security Issues

When reporting bugs, please include:
- OS, Python, Git, and rclone versions
- Command invoked (with personal paths/names replaced)
- Relevant output or error message

**Important**: Remove all tokens, OAuth secrets, API keys, `rclone.conf` contents, remote credentials, and private repository data before posting logs or issues.

For a security-sensitive vulnerability, prefer private reporting if the repository provides it. Do not publish exploit details or sensitive logs in a public issue.
