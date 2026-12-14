# CLI-REPIN a1
Status: BUILT
Branch: hive/CLI-REPIN-a1
Commit: 8ea3693f50b46dc09de463c026451815303c66d1
Changed: scaffold/runner/lanes.yaml

1. Python stdlib matched the decision and official-verification.json to the Codex 0.177.4 Windows x64 asset (389464880 bytes) and Claude 2.1.346 platforms.win32-x64 (309195424 bytes). Checked metadata hashes, recorded signature exit 0 and fingerprint 31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE. Relied on the packet for signature verification.
2. Original HEAD with exactly two substitutions equaled working and staged bytes, including CRLF. File SHA-256 4c43603f2959536d5ac2f42f0b1664e77c9192e9e7a384444b442e447098039f.
3. Hashes of both installed files matched. Offline Python comparator rejected each one-bit pin alteration. No CLI or lane launched.

Commands (exit 0 unless noted): PowerShell file reads, git rev-parse/branch guards, status, ls-files --eol, show, python -I -B - checks and edit, git diff, git add and identity-scoped commit on exact path. Default git diff --check flagged existing CRLF at both replacements (shell exit 1). git -c core.whitespace=cr-at-eol diff --check exited 0 for working and staged files.
Logs: command transcript only. Evidence in this packet.
Failure class: none
Tokens and peak resources: unknown
Wall time from initial branch inspection: 58s
