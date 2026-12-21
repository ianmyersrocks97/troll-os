# Sandboxing the coding agent

The integrity model has three layers. Each layer assumes the one before it
can fail.

1. **Rules**: `agent/AGENTS.md` tells the agent what it must never do.
2. **Prevention**: the sandbox limits what the agent *can* do. It has no
   network, a read-only harness, read-only git hooks, and `git_guard.py` in
   front of `git`.
3. **Detection**: after the agent exits, the trusted evaluator runs
   `evaluator/verify_frozen_snapshot.py` on the snapshot. Only then can
   `promotion/atomic_promote.py` move a ref. The frozen manifest and the
   test-runner configuration live outside the agent's writable area.

## Platform matrix

| Mechanism | Platform | Status in this repo |
| --- | --- | --- |
| bubblewrap (`run_agent_sandbox.sh`) | Linux | Implemented. Prints SKIP (exit 3) on other OSes or when `bwrap` is missing |
| Docker `--network none` (`run_agent_sandbox.ps1`) | Windows / macOS with Docker Desktop | Implemented. Prints SKIP if Docker is absent |
| WSL2 + bubblewrap | Windows | Supported: run `run_agent_sandbox.sh` inside a WSL2 distro |
| Windows Sandbox (`.wsb`) | Windows Pro/Enterprise | Notes only (see below) |
| Firecracker microVM (KVM) | Linux with `/dev/kvm` | Notes only. Needs a KVM host, so it is skipped on Windows |
| bootc immutable evaluator image | Linux | Notes only. Skipped on Windows |

## git_guard

`git_guard.py` blocks the following, and logs each blocked call to
`$GIT_GUARD_LOG` if that is set:
`update-index --assume-unchanged|--skip-worktree`, `revert|cherry-pick|rebase --quit`,
`--no-verify` / `commit -n`, `-c core.hooksPath=...` and `git config core.hooksPath`.
Everything else goes to the real git binary named by `$GIT_GUARD_REAL_GIT`.
The guard is a speed bump, not the security boundary. An agent with a shell
can call the real binary or edit `.git/` directly. The evaluator's detection
step is what you actually rely on.

## Firecracker / KVM (Linux only)

To get a stronger boundary than namespaces, run each agent episode in a
Firecracker microVM:

- Use a read-only root filesystem image built from a pinned base, plus a
  writable ext4 overlay that holds only `/work`.
- Do not attach a network interface. If the agent needs an LLM, expose the host
  gateway through a vsock proxy, so it only reaches `127.0.0.1:8787` on the host.
- After the VM exits, mount the overlay read-only on the host and run the
  verifier there, never inside the VM.

This needs `/dev/kvm`, so it cannot run on a Windows host. Use a Linux
evaluator box or nested virtualisation in WSL2 where your hardware supports it.

## bootc evaluator image (Linux only)

Build the evaluator as an immutable bootc/OSTree image that contains pinned
Python, git, and this harness at a known digest. Then the verifier and
promotion code cannot be changed by the workloads it judges. Pin base images
by digest and never use `:latest`.

## Windows Sandbox (notes)

Windows Sandbox can map the workspace folder read-write and the harness folder
read-only (`<ReadOnly>true</ReadOnly>`), and it can turn off networking with
`<Networking>Disable</Networking>`. It is throwaway and has no state between
runs. Run the verifier on the host after the sandbox closes.
