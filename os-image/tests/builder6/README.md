# Builder6 offline Debian resolver check

This is one disposable Fedora builder trial. Its new measurement is the list of
Debian packages selected by the real debootstrap 1.0.141 resolver for trixie
amd64 minbase. The complete signed mirror is attached. The resolver reads the
base suite only. The offline host check separately verifies the security and
updates suites, all 379 package archives, and the precise 78 archives needed
for this selection.

## Approval boundary

The frozen approval in `W14-GUEST/a1/approval.md` covers local, zero-spend,
offline disposable comparison work with existing systems preserved. The
builder5 configuration gate approved the two live-build commands only.
Builder6 adds one fixed resolver command under Ian's continuing local Debian
build and test instructions. Review this separate proposal and confirm that
scope before launching. The digest binds the reviewed source bytes. It does
not confer approval. No product or release decision follows from this test.

The only additional Debian command requested is

```sh
/usr/sbin/debootstrap --print-debs --force-check-sig --keyring=/usr/share/keyrings/debian-archive-keyring.pgp --arch=amd64 --variant=minbase --components=main trixie /lab/builder6-target file:///mirror/debian
```

The pinned script assigns only `finddebs printdebs kill_target` in this mode.
Its first and second stages contain the root and sane-mount checks. Neither
stage runs. The script calls ordinary tools including the shell, gpgv, perl,
grep, xz, dpkg architecture query, apt-config and coreutils. It removes its
own newly created target inside the disposable chroot. No package is installed
or configured, no maintainer scripts run, and no additional filesystems are
mounted. The existing readback and live-build configuration still run.
There is no product boot, image publication, network access in the guest,
physical device access or change to the old VM. Preserve the builder scan's
355 matches including 94 High and 36 Unknown and the separate product's
four Critical advisories. These checks grant no waiver.

## Run locally

Use the existing unprivileged `hexgenie` WSL distribution. Start PowerShell
in `D:\hive-work\genesis-1217` on `hx/genesis-1217`. The first two commands
do not launch QEMU. Tests use local temporary fixtures. Preflight performs
read-only input checks and gpgv uses disposable temporary files.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/builder6/test_builder6.py -v
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/builder6/run.py --preflight
```

After independent review, compare the preflight code hashes below to the
approved bytes. Run this command once only for matching reviewed sources.

```powershell
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/builder6/run.py --run-reviewed 79a409f57c1f01fa53801ac632d6b3b627ca7627d705f8a45ee977ba4a685797
```

The launcher has no free-form guest arguments, alternate roots, image paths,
signature overrides, mount options or network switches. A source change
requires a fresh comparison and review. The earliest signed metadata expiry
is 2026-12-22 14:12:13 UTC. STOP and expiry checks apply before and during
the trial. Refresh and review authenticated inputs if the pins expire or
change. Do not set the host or guest clock back.

## Source checks

The frozen packet root is
`D:\hive-work\hx-resume-20261213\integration\ledger\overseer\packets`.
No outputs are written to it. `run.py` pins the old approval, gate, host,
toolchain, fixture and source manifests. `evidence.py` uses the pinned
builder5 checked seed, verified SQL and configuration oracle and environment
record. It changes only the per-boot challenge and the extra constrained
guest procedure. `guest.py` is inserted into the existing literal Python
heredoc. The host compiles it without invoking its guest procedures.

| Input | SHA-256 |
| --- | --- |
| run.py | `c5d02ac7fdf7d4f833ee1e3022a5c1db45c21869db028208a934e123bfe6d439` |
| guest.py | `0d4fbe0b6d0e2d3e4c8c845e8d30aa4872a6313c20053541e2d845759804e36b` |
| evidence.py | `2fcf7bfb11d6dcc5459a265d69ad43645b02aad5657e93b7872341049f352d4b` |
| host_library.py | `01420752ce2db2df859dad66b761fec7530324568d93fab4665cbccf4534012f` |
| ../mirror_media.py | `6d7368ffd71eb09c1d41ec2cdc695d8cc55d0456551fcfed034a29b89beb7bec` |
| Stock Fedora 44 backing | `28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f` |
| W14-DUAL/a1/deb1/packages.raw | `3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451` |
| W14-DUAL/a1/builder5/checked-seed.json | `0be85afff7357cbcb36a7fe0db0ace67f1fa0886634584ba923dbd39c9a79082` |
| mirror/full-a/mirror.tar, 424202240 bytes | `814cda2f81d0a26f9195d4e561f9e5ca0e142508eb596e0a867792ee86bec45a` |
| Unpacked mirror inventory, 391 regular files | `6edf6c15d645f4bddf96f7d8c9f498c21ab316a3908e282561ee63e44d015425` |
| Sorted minbase names, one per line with final LF | `ea2650348db3a7daa4381394459d6e122369d4aa541116373098c2090b376630` |

The WSL host retained its 493 QEMU files and 40 links. One of the 48
original system libraries has since received an Ubuntu security update.
The existing `libbpf.so.1.3.0` is accepted only at its frozen digest or
after verifying the following exact exception. No library is replaced.

- `host_library.py` authenticates the pinned local 16 December noble-security
  InRelease against the Ubuntu keyring with signer
  `F6ECB3762474EDA9D21B7022871920D1991BC93C`.
- The signed amd64 index identifies `libbpf1` version `1:1.3.0-2ubuntu0.1`.
  The immutable input at
  `D:\hive-work\genesis-checks-1217\builder6-inputs\libbpf1_1.3.0-2ubuntu0.1_amd64.deb`
  must have 165934 bytes and SHA-256
  `1c0677a80d29c4b7c0a3c6904893bac922f60d1e4cc0d731024b4722a8d9d30b`.
- The verifier decompresses the signed archive in memory with the already
  pinned libzstd. It compares all 387728 bytes of the regular ELF file to
  the installed library. Its SHA-256 is
  `d0671e9adc6b6c74669a23a2242dae8011c711254ec46d4410a8aa82e21fcb0a`.
  Unexpected index rotation, package changes and all other drift stop the run.

## Limits and disposal

- Host checks require uid 1000, the exact WSL paths and interpreter flags,
  KVM access, over 102 GB free, more than 5000000 KiB available RAM and the
  existing 60 GB reservation envelope. A single exclusive builder6 directory
  lock prevents competing rehearsals. The old build disk is never attached.
  Its inode, size and modification time must still match builder5.
- QEMU runs sandboxed, two vCPUs, 2048 MiB RAM, 250 seconds, a 5 GiB
  virtual overlay and no NIC, shares, graphical display or listener.
  The only writable guest drive is vda. The NoCloud medium, builder packages
  and mirror are read-only raw virtio vdb, vdc and vdd. QMP on dedicated
  pipes must report KVM, all four exact drives and a normal guest shutdown.
  Host limits are 6000000000 overlay bytes, 6100000000 bytes per QEMU
  output file, 4 MiB console and 1 MiB per diagnostic pipe.
- Fedora checks the four device identities, read-only flags and sizes,
  loopback-only network, unmounted builder media and absence of mounts under
  the tool root. It verifies the raw mirror before reflecting only regular
  files into the guest. The resulting root-owned read-only files are hashed
  again. The alias `trixie -> sid` restores the package's original link
  omitted by builder5's restricted link filter. A fresh target is mandatory.
- The new subprocess drops all groups and real, effective and saved uid/gid
  to 65534 after chroot. It inherits the fixed minimal builder environment,
  no credentials or media handles. The existing 15 CPU seconds per process,
  512 MiB address space, 64 files, 64 processes and zero core limits remain.
  The resolver alone has an 80 second wall deadline, 64 KiB per output pipe
  and 64 MiB per file for the 56634892-byte uncompressed index. Its process
  group is killed on timeout. The original live-build limits stay unchanged.
- The printed evidence directory is
  `D:\hive-work\genesis-checks-1217\builder6-<challenge>`.
  To abort, create `STOP` there or in the checks root. The source checkout,
  frozen integration, their overseer directories, frozen guest and dual
  packets, builder5, builder6 sources, library input and mirror directories
  are also checked. Only the owned child is terminated. Cleanup allows
  specific regular files with a single hard link and removes empty scratch
  directories. Links, unknown files and a stale lock require inspection.
  A hard host crash can leave the scratch directory and lock behind.
- `evidence.json` is created exclusively. It contains the argv and source
  digests, phase names, diagnostics counts, QMP checks, boot ID, challenge,
  bound serial evidence, overlay digest and preservation checks on success.
  Full console data and the disposable overlay are discarded. Accept only
  exit zero, `status=resolver-verified`, `cleaned=true`, `preserved=true`,
  the 78 exact names and all 11 rejected stale, duplicate and missing
  controls. Interrupted or incomplete observations have no admission value.
  The launcher must be trusted to establish boot identity. The serial
  challenge alone is insufficient.
