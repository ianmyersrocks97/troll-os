"""Exercise the unmodified native picker with fixed synthetic camera fixtures, in a private test home."""
import argparse
from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

SOURCE = "06e33c90fbd01d540c2800b1a55a00dfd8ee83f4"
RECOVERY = "736929ee22f4ce1f1edb6d9826e8c0c024e5a602"
RECOVERY_INTENT = "8e20a15244d95e9a85db081d2792fe33da89943cc90531e2549077841c4124f7"
MANIFEST = "d0119c630a8a9a5ebbc7f02385f2236e515b5164e0f177d492805f3fa5c20d34"
MODULES = {
    "kiosk_contract.py": "4df57b2439aa1e2974682b5bb185fc5720fa64a7df0fc4b1e5edd3205a298d5e",
    "kiosk_files.py": "990a75cb0f6079a55856b22d9325f9ddc54445cd3eb5f7eb63bff99a9f56d3b0",
    "kiosk_host.py": "d527efd8f54b90d7672cbababf6dc1b5d5055dbcad444e6df92587c6e663f077",
    "kiosk_intent.py": "d50c2f890e9eb1af9a6cb24e350345ce7346eba9958bf388d5e47b621fec5d21",
    "kiosk_microphone.py": "d54b45997ac449fd2b854cff73670f30e68cfd7f8c1296c49eb6632e971342ca",
    "kiosk_protocol.py": "3453b50b3e8f4a31bb95d5067b90b7ab4f59c3abb7407efb048dc6366b86c6b2",
    "kiosk_shortcuts.py": "897ead6eed4f2672be66297b86e384b291d3d30542e0b547f4ce9467feeb3ce4"
}


def checked(path, digest, limit):
    assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= limit
    data = path.read_bytes()
    assert len(data) <= limit and sha256(data).hexdigest() == digest, path.name
    return data


class LocalProfile:
    """Only the profile ID and STOP generation are simulated. There is no coordinator here."""
    _profile = "p_0123456789ab"
    generation = 1

    def status(self, *, live_epoch):
        assert live_epoch is True
        return self.generation


def exercise(k, home, fixtures, digests):
    k._HOME = home
    intent = LocalProfile()
    picker = k.NativeFiles(intent)
    assert picker.inputs() == () and (k._MAX_INPUT, k._MAX_OUTPUT) == (8 << 20, 32 << 20)
    base = home / picker.folder
    assert base.resolve() == base and home in base.parents
    sizes = {}
    for name, digest in digests.items():
        data = checked(fixtures / name, digest, k._MAX_INPUT)
        sizes[name] = len(data)
        with (base / name).open("xb") as f:
            f.write(data)
    for name, size in (("limit.bin", k._MAX_INPUT), ("excess.bin", k._MAX_INPUT + 1)):
        with (base / name).open("xb") as f:
            f.truncate(size)
    available = {choice.name: choice for choice in picker.inputs()}
    assert set(available) == set(digests) | {"limit.bin"}
    boundary = picker.select([available["limit.bin"]], "keyboard")
    assert len(boundary.copies[0][1]) == k._MAX_INPUT
    del boundary
    pairs = []
    for n in (1, 2):
        for names in combinations(sorted(digests), n):
            total = sum(sizes[name] for name in names)
            try:
                picked = picker.select([available[name] for name in names], "keyboard")
            except k.IntentError as error:
                assert str(error) == k._PICK and total > k._MAX_INPUT
                accepted = False
            else:
                assert total <= k._MAX_INPUT
                wire = picked.contents(intent)
                assert [item["name"] for item in wire] == list(names)
                for entry in wire:
                    binary = b64decode(entry["b64"], validate=True)
                    assert sha256(binary).hexdigest() == digests[entry["name"]]
                accepted = True
                del wire, binary, picked
            if n == 2:
                pairs.append(dict(names=names, total=total, accepted=accepted))
            else:
                assert accepted
    selection = picker.select([available["main10.mp4"]], "pointer")
    intent.generation += 1
    try:
        selection.contents(intent)
    except k.SessionChanged:
        pass
    else:
        raise AssertionError("Stale input selection")
    # Check only proposed result metadata. No output, task or service is created.
    checks = {}
    for name, mime, size, expected in (
        ("exact.mp4", "video/mp4", k._MAX_OUTPUT, True),
        ("excess.mp4", "video/mp4", k._MAX_OUTPUT + 1, False),
        ("main10.mov", "video/quicktime", sizes["main10.mov"], False),
        ("test.mkv", "video/x-matroska", 4096, False),
    ):
        output = dict(id="result", name=name, type=mime, bytes=size, sha256="a" * 64)
        state = dict(kind="intent", state="done", id="genie-" + "b" * 32,
                     plan_sha256="c" * 64, profile_id=intent._profile, outputs=[output])
        try:
            item = k.Result.parse(state, intent._profile)
        except k.IntentError as error:
            assert str(error) == k._INVALID and not expected
        else:
            assert expected and item.name == name and item.size == size
        checks[name] = expected
    assert len(pairs) == 28
    return dict(singles=sizes, pairs=pairs, accepted_pairs=sum(p["accepted"] for p in pairs),
                max_selection_bytes=k._MAX_INPUT, max_result_bytes=k._MAX_OUTPUT,
                result_metadata_accepted=checks, exact_input_limit=True,
                oversized_input_hidden=True, stale_selection_rejected=True)


def main():
    if not (sys.flags.isolated and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use python -IB with assertions enabled")
    if os.name == "posix" and os.geteuid() == 0:
        raise SystemExit("Use an unprivileged profile")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tree", type=Path)
    ap.add_argument("fixtures", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--revision", choices=[SOURCE, RECOVERY], default=SOURCE)
    args = ap.parse_args()
    pins = MODULES.copy()
    if args.revision == RECOVERY:
        pins["kiosk_intent.py"] = RECOVERY_INTENT
    src = args.tree.resolve(strict=True) / "os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie"
    fixtures = args.fixtures.resolve(strict=True)
    manifest = checked(fixtures / "manifest.json", MANIFEST, 16384)
    digests = json.loads(manifest)["fixtures"]
    assert set(digests) == {n + ext for n in ("main10", "rext", "high10", "high422") for ext in (".mov", ".mp4")}
    with TemporaryDirectory(prefix="picker-", dir=args.work.resolve(strict=True)) as folder:
        root = Path(folder)
        home, code = root / "home", root / "code"
        home.mkdir(mode=0o700)
        code.mkdir(mode=0o700)
        for name, digest in pins.items():
            with (code / name).open("xb") as target:
                target.write(checked(src / name, digest, 1048576))
        sys.path.insert(0, str(code))

        def restrict(event, _):
            if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
                raise RuntimeError("No external service or child is needed")

        sys.addaudithook(restrict)
        import kiosk_files
        for name in pins:
            assert Path(sys.modules[name[:-3]].__file__).resolve() == code / name
        result = exercise(kiosk_files, home, fixtures, digests)
    assert not root.exists()
    for name, digest in digests.items():
        checked(fixtures / name, digest, 8 << 20)
    assert checked(fixtures / "manifest.json", MANIFEST, 16384) == manifest
    print(json.dumps(dict(result, source=args.revision, source_files=pins, manifest=MANIFEST,
                          platform=sys.platform, utc=datetime.now(timezone.utc).isoformat(),
                          scope="Native picker source only. Synthetic profile and epoch. No service, actual export, codec, UI or GPU."), indent=2))


if __name__ == "__main__":
    main()
