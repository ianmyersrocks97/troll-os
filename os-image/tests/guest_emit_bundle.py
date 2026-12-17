"""Host-side assembly for disposable guests. Pure in-memory overlay, no image writes."""
from hashlib import sha256
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN = "ed60dc62b1c5980ae70f1fba951f6dd6b75d4445be4c8f6a58bfd0ba49e68d4f"


def bundle(image_id):
    """Return files for the coordinator to put on the verified trial image only."""
    host = runpy.run_path(str(HERE / "product_probe.py"))
    host["guard"]()
    require = host["require"]
    require(type(image_id) is str and re.fullmatch("[A-Za-z0-9._:+-]{1,128}", image_id),
            "build image id")
    emitter = host["read"](ROOT, "os-image/tests/guest_emit.py", PIN)
    guest = runpy.run_path(str(HERE / "guest_emit.py"))
    _, controller, base = host["stock"]()
    inventory = host["inventory"]()
    require(host["payload_digest"](inventory) == guest["PAYLOAD"]
            and inventory[guest["MANIFEST"]] == guest["MANIFEST_HASH"], "product pins")
    require(controller.FILES == guest["FILES"] and controller.ORACLE == guest["ORACLE"]
            and controller.ARCHIVE == guest["ARCHIVE"], "comparison pins")
    profiles = host["profiles"](host["load_evidence"](), base)
    require({p["os"]: (p["id"], p["python"], p["sqlite"]) for p in profiles.values()} ==
            guest["PROFILES"], "guest profiles")
    # Rebuild the public SQL archive from this checkout. Never run its controller's external paths.
    files = {}
    for name, path in {
        "comparison_fixture.py": "os-image/scripts/comparison_fixture.py",
        "sqlcheck.py": "evals/hive_sql/sqlcheck.py",
        "shop.sqlite": "evals/hive_sql/data/shop.sqlite",
    }.items():
        source = ROOT / path
        require(source.resolve(strict=True) == source and source.stat().st_size <= 32768, "fixture file")
        data = source.read_bytes()
        if name.endswith(".py"):
            data = data.replace(b"\r\n", b"\n")
        require(sha256(data).hexdigest() == controller.FILES[name], "comparison input")
        files[name] = data
    files["cases.json"] = controller.wire(controller.CASES)
    checked = controller.verify_archive(controller.pack([(k, files[k]) for k in controller.FILES]))
    folder = guest["RIG"] + "/"
    contents = {folder + "guest_emit.py": emitter, folder + "image-id": (image_id + "\n").encode("ascii")}
    contents.update({folder + "fixture/" + name: data for name, data in checked.items()})
    host["guard"]()
    return contents
