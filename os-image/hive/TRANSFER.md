# Portable state and offline first boot

Extend the existing HIVE image with a standalone transport command. The current
Linux transfer fixture tests two I/O snippets and cannot transfer whole state.
Reuse Git's bundle format and the project's locked cryptography library.

## Transfer

Run the Python 3.11+ CLI with isolated imports and bytecode disabled. In the
guest the command is installed as /usr/bin/hive. On Windows substitute the
project interpreter followed by -IB os-image/hive/hive. Send exactly 32 random
bytes from the credential broker through private binary stdin, then close the
pipe. Never supply text passwords, command-line keys or environment secrets.

    hive export PORTABLE_DIRECTORY NEW_ARCHIVE
    hive import ARCHIVE NEW_PRIVATE_DIRECTORY

Operate on a frozen, trusted, pre-reviewed portable snapshot and an exclusive
local destination. The destination parent must exist. Use NTFS or ext4 with
hard links for archive publication. Keep the key separate from the transfer.
Reauthenticate from the guest. No login state is required or restored.

Supply every category below. Only explicitly prepared portable JSON and inert
model or Git blobs are admissible. Do not point this command at a profile.
The sensitive-field filter cannot prove arbitrary files or history free of
secrets. Independently scan them before staging. The source directory and all
parents must remain private and unchanged for the whole operation.

- memory, ledger, receipts, adapters, config, skills contain reviewed JSON
  exports including receipt indexes, adapter descriptors and skill packs.
- recipes/*.json contains a capability identifier and bindings keyed by
  windows and linux. Bindings are identifiers and never shell commands.
- models contains local GGUF or safetensors files. Each registry JSON file
  contains an array of Windows and relative Linux paths, for example
  [{"windows":"D:/Store/example.gguf","linux":"models/example.gguf"}].
- t3/projects.json contains only a list of project identifiers.
- repo/history.bundle is a full git bundle created with --all from the
  reviewed repository. Verify source refs separately before real migration.

HXFER v1 derives a distinct AES-256-GCM key per archive using HKDF-SHA256
with a random 32-byte salt. Nonce zero authenticates the encrypted sorted
manifest with byte lengths and SHA-256 digests. Increasing 96-bit counters
authenticate 1 MiB chunks. Import verifies each digest and Git pack in a
private temporary directory before promotion. Imported files stay inactive.
The transfer does not install code or switch the running profile.

## Guest integration

Enable hexgenie-selftest.service in the unprivileged user manager and provide
a private writable /var/lib/hexgenie/firstboot directory. A transfer.hx there
requires transfer.key provisioned through the manager's credential store
or inherited credentials. The unit requests that credential by name. If
there is no bundle the credential is optional. Missing or incorrect keys
block import. Only a successful run publishes selftest.done. A blocked
selftest.json report permits a retry on the next start. If import already
succeeded, a retry authenticates the manifest, checks restored files and
Git integrity, and never overwrites the existing state.

The default reserve is 150 GB. A 512 MiB reserve applies only for snapshots
up to 128 MiB on the disposable Fedora 44 guest's private /opt/hx tmpfs.
The gate checks KVM or QEMU, UID 1000, ownership and permissions, a nodev
and nosuid mount, loopback-only networking, and read-only vdb and vdc.
The launcher separately enforces host drive headroom.

The image must supply trusted executable probes named cpu-inference,
gpu-inference and replay under /usr/lib/hexgenie/checks, plus the user units
hexgenie-hive.service, hexgenie-genie.service, hexgenie-t3.service and
hexgenie-idle.timer. Each probe must validate the result before returning
zero. Their raw outputs are suppressed. Virtual boots defer GPU checks.
An exit code of 2 indicates missing or failed prerequisites. A zero exit
only summarizes these checks. Actual offline boot, service readiness and
cross-OS retained task parity require separate evidence.

## Fixture verification

    python -IB os-image/tests/test_transfer_a2.py -v

Tests use a temporary two-commit Git repository, synthetic model bytes and
mocked guest operations. No real inference, boot or user data is involved.

