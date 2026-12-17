# Disposable Debian package selection

The December 15 offline trial approval covers this development guest. Ian approved continued development and testing on December 16. Only the stock virtual builder and a disposable overlay may run. The resolver lists dependencies as an unprivileged user. It cannot install a system or change the physical machine. The scope is the [builder6 command and restrictions](../../os-image/tests/builder6/README.md).

Independent review reproduced 15 controls and the preflight for the five-source digest `79a409f57c1f01fa53801ac632d6b3b627ca7627d705f8a45ee977ba4a685797`. The parent checked the preserved builder inputs and captured an external snapshot of the seven builder files before committing them. SHA-256 of that backup is `2258e2335ca018db5228f46e732cc7f972c7dbfba75e00b04842e54c93b797b7`.

The previous release of Ubuntu's libbpf library differs from the builder5 lock. The dedicated distribution's apt history identifies an unattended upgrade beginning at 2026-12-16 06:51:49. Its dpkg log records version `1:1.3.0-2ubuntu0.1` installed at 06:51:52. These are distro log times. No package was installed by the trial. The host verifier matched the installed library to all 387,728 bytes of the library in the package from the signed noble-security index. It checks the original keyring, release, index, package, content, and unchanged remainder of the toolchain before each run.

Preflight and the actual resolver are separate tests. Success on either leaves product boot, guest activation, installed inventory, advisory triage and rollback open.
