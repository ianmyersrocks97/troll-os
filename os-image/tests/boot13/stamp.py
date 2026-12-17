"""ExecStartPost after a clean product-emitter exit, under the same enforced profile."""
import os
from pathlib import Path
import re
import sys


def main():
    if not (sys.platform == "linux" and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and not sys.flags.optimize and sys.executable == "/usr/bin/python3"
            and sys.argv == ["/usr/lib/hexgenie-boot13/stamp.py"]
            and os.getresuid() == os.getresgid() == (65534,) * 3 and set(os.getgroups()) <= {65534}):
        return 1
    attr = Path("/proc") / str(os.getpid()) / "attr/apparmor/current"
    with attr.open("rb") as f:
        if f.read(256).removesuffix(b"\n") != b"hexgenie-emitter (enforce)":
            return 1
    claim = Path("/run/hexgenie-product-probe/challenge-used")
    if claim.resolve(strict=True) != claim:
        return 1
    with claim.open("rb") as f:
        token = f.read(33)
    if not re.fullmatch(b"[0-9a-f]{32}", token):
        return 1
    frame = b"HX_PRODUCT_EXIT_0:" + token + b"\n"
    return 0 if os.write(1, frame) == len(frame) else 1


if __name__ == "__main__":
    sys.exit(main())
