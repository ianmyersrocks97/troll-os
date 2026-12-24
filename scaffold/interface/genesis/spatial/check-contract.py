"""Offline JSON Schema and East Asian Width checks for the Home Room pack."""
from json import loads
from pathlib import Path
from subprocess import check_output
from unicodedata import east_asian_width, category

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent


def validator(version):
    schema = loads((HERE / f"stagebeat-v{version}.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def check():
    # Generate the universal text through the actual renderer export, including
    # controls, ambiguous symbols, CJK and an astral code point as fault cases.
    data = loads(check_output([
        "node", "--input-type=module", "-e",
        """import {LOCAL_PACK} from './boards.mjs'
        import {terminalText} from './ink.mjs'
        const ascii=[...Array.from({length:95},(_,n)=>32+n),0,9,10,27,127,0x03a9,0x4e00,0x1f30d]
        const text=terminalText({cols:ascii.length,rows:1,ascii})
        console.log(JSON.stringify({pairs:LOCAL_PACK,text}))"""
    ], cwd=HERE))
    text = data["text"]
    assert text == "".join(map(chr, range(32, 127))) + "????????\n"
    assert all(east_asian_width(cp) in {"Na", "N", "H"} and
               category(cp)[0] not in "CM" and cp.isprintable() for cp in text[:-1])
    v1, v2 = validator(1), validator(2)
    base = dict(action="STAGE_INTRO", god_id="genie", room_id="03_hall_of_mirrors",
                emotion_index=0, camera_shot="DESK_MEDIUM", dialogue="")
    v1.validate(base)
    assert not v2.is_valid(base)
    count = 0
    for item in data["pairs"]:
        fields = dict(base, version=2, god_id=item["god_id"], room_id=item["room_id"],
                      dialogue="A guide 🌒", theme="plain", place="Z2")
        for action in v2.schema["properties"]["action"]["enum"]:
            sample = dict(fields, action=action)
            if action == "SET_MODE":
                sample["mode"] = "GENIE"
            elif action == "ADD_PROP":
                sample["prop_id"] = item["props"][0]
            v2.validate(sample)
            count += 1
        for fault in [
            dict(version=True), dict(emotion_index=11), dict(place="slot:place:P01"),
            dict(dialogue="<script>"), dict(dialogue="☀" * 181), dict(dialogue="\x00"),
            dict(action="SET_MODE"), dict(mode="PANTHEON"), dict(action="ADD_PROP"),
            dict(action="ADD_PROP", prop_id="../room"), dict(realm="backup_history"),
            dict(god_id="hermes" if item["god_id"] != "hermes" else "poseidon"),
        ]:
            assert not v2.is_valid({**fields, **fault}), fault
    assert count == len(data["pairs"]) * 7                # every scene pair with every action
    print("Passed v1 and", count, "v2 action bindings, 720 rejections and 103 universal glyph cells")


if __name__ == "__main__":
    check()
