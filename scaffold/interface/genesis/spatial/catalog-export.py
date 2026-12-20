"""Export the local visual catalog using the same builders as /api/v4/slots/world."""

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))

from scaffold.stage6.pack_and_slots import (  # noqa: E402
    DEFAULT_PACK,
    MAX_LABEL_LEN,
    build_menus_from_slots,
    build_world_map,
    load_slots_and_packs,
)


def titles_in(world):
    titles = {}
    for region in world["regions"].values():
        for place in region["places"]:
            for slot in [place, *place["positions"], *place["domains"]]:
                titles[slot["slot_id"]] = slot["title"]
    return titles


def export():
    catalog = load_slots_and_packs()
    world = build_world_map(DEFAULT_PACK, catalog=catalog)
    baseline = titles_in(world)
    titles = {
        pack: {
            sid: title
            for sid, title in titles_in(build_world_map(pack, catalog=catalog)).items()
            if title != baseline[sid]
        }
        for pack in catalog["packs"]
    }
    menus = {
        edition: build_menus_from_slots(DEFAULT_PACK, edition, catalog=catalog)
        for edition in catalog["editions_by_id"]
    }
    return {
        "labelLimit": MAX_LABEL_LEN,
        "world": world,
        "menus": menus,
        "titles": titles,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check the committed snapshot")
    args = parser.parse_args()
    destination = HERE / "world.json"
    expected = (json.dumps(export(), ensure_ascii=False, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )
    if args.check:
        if not destination.is_file() or destination.read_bytes() != expected:
            raise SystemExit("spatial/world.json differs from the World Mapper export")
        print("spatial/world.json matches the World Mapper export")
    else:
        destination.write_bytes(expected)
