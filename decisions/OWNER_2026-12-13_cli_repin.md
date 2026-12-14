# Owner decision for CLI pins | 2026-12-13

> Owner decision, 2026-12-13: if the installed codex and claude CLIs verify as official releases against their official package or release checksums, re-pin them to the installed versions. Record old and new hashes and versions in decisions/OWNER_2026-12-13_cli_repin.md. If either can't be verified, leave it blocked and continue with what can run.

## Verification for Windows x64

The two installed executables matched the published SHA-256 values and file sizes. The release evidence below authorizes only the two digest changes in scaffold/runner/lanes.yaml. Neither executable was installed, upgraded or reconfigured. The separate S0-08 live smoke hold still applies.

| CLI | Previous version | Previous SHA-256 | Verified version | Verified SHA-256 |
|---|---|---|---|---|
| claude | 2.1.332 (Claude Code) | e6652f9170a07df45f1db3e0520f1df0f7b385181ff74f70f49398a67b5fd320 | 2.1.346 (Claude Code) | 04bb534359956e47bd24441143fa86687b55054b6fc4ed7951ae7428589a655a |
| codex | codex-cli 0.159.2 | 52f75c649bebb8001102a1dd129c1ea6d02b0940321e6d7e82ee0526753bd58a | codex-cli 0.177.4 | a7e945068d6eee4c2f6ffbaf0e7532fb1f2fbee787f87c967c0303d81a19b03b |

The old versions and hashes come from the owner worktree's evidence/s0-08-builder/cli-pins.json and the unmodified lane file at c49e476. The continuation records the following release evidence.

- [OpenAI Codex 0.177.4](https://github.com/openai/codex/releases/tag/rust-v0.177.4) lists the codex-x86_64-pc-windows-msvc.exe asset. Its [release metadata](https://api.github.com/repos/openai/codex/releases/tags/rust-v0.177.4) specifies the digest and 389,464,880 bytes.
- [Claude Code 2.1.346 manifest](https://downloads.claude.ai/claude-code-releases/2.1.346/manifest.json) specifies platforms.win32-x64.checksum and 309,195,424 bytes. The [detached signature](https://downloads.claude.ai/claude-code-releases/2.1.346/manifest.json.sig) verified with gpgv against the [Anthropic release key](https://downloads.claude.ai/keys/claude-code.asc). The signer fingerprint 31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE matches the [published verification instructions](https://code.claude.com/docs/en/setup#verify-the-manifest-signature).
- [Machine-readable evidence](../ledger/overseer/packets/CLI-REPIN/a1/official-verification.json) includes installed paths, versions, sizes and hashes. Original metadata, the public key, and the signature are preserved in the same packet.
