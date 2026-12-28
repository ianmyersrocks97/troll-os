"""python -m pytest test_fingers.py   (numpy; reads packs on disk, writes nothing). A fist closes round the item without going through it, the rest of the
god stays as he was, and a hand that cannot be read is left alone."""
import numpy as np
import pytest

import fingers
import pack_home
import walk

FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")


def packs(god):
    return {q: (pack_home.ROOM / f"{god}{end}.glb").read_bytes() for q, end in (("full", ""), ("lean", "-lean"))}


def skin(glb):
    file = fingers.File(glb)
    names = [file.doc["nodes"][j]["name"].removeprefix("J_Bip_") for j in file.doc["skins"][0]["joints"]]
    at = file.doc["meshes"][0]["primitives"][0]["attributes"]
    points, joints, weights = (file.read(at[k]) for k in ("POSITION", "JOINTS_0", "WEIGHTS_0"))
    table = np.zeros((len(points), len(names)))
    np.add.at(table, (np.arange(len(points))[:, None], joints.astype(int)), weights)
    return file, names, points, table


@pytest.mark.parametrize("god, kind, bones", [("poseidon", "mitten", 12), ("sun_wukong", "five", 30)])
def test_a_fist_closes_round_the_item(god, kind, bones):
    before = packs(god)
    made, record = fingers.add(before)
    assert record["bones_added"] == bones and {h["fingers"] for h in record["hands"].values()} == {kind}
    fist = record["hands"]["R"]
    assert fist["does"] == "closed round the item" and fist["deepest_mm"] < 3
    assert all(v < 3 for v in fist["nearest_mm"].values()), "every finger and the palm touch it"
    assert max(record["shaft_gave_in_deg"].values()) < 15
    for q in before:
        assert len(made[q]) < 4 * 1024 * 1024 and len(made[q]) < 1.1 * len(before[q])
        (old, was, points, a), (new, now, same, b) = skin(before[q]), skin(made[q])
        assert now[:22] == was and all(n[2:-1] in FINGERS for n in now[22:]) and np.array_equal(points, same)
        assert np.allclose(b.sum(1), 1, atol=1e-5)
        moved = b[:, 22:].sum(1) > 0
        assert moved.any() and np.allclose(a[~moved], b[~moved, :22], atol=1e-3), "only the hands have changed"
        assert (a[moved][:, [was.index(f"{s}_{n}") for s in "LR" for n in ("Hand", "LowerArm")]].sum(1) > .02).all(), "a finger pulls at nothing but a hand"
        for clip in new.doc["animations"]:                 # an act ends as he stands, fingers too; nothing else speaks of fingers
            for c in clip["channels"]:
                node = new.doc["nodes"][c["target"]["node"]]
                if node.get("name", "")[8:-1] in FINGERS:
                    assert clip["name"] in ("GIVE", "TAKE")
                    rows = new.read(clip["samplers"][c["sampler"]]["output"])
                    assert min(abs(rows[0] @ node["rotation"]), abs(rows[-1] @ node["rotation"])) > 1 - 1e-6


def test_a_hand_that_cannot_be_read_stays_as_it_was(monkeypatch):
    ball = np.random.default_rng(1).normal(size=(900, 3))
    ball = .05 * ball / np.linalg.norm(ball, axis=1)[:, None] + (.06, 0, 0)
    near = np.argsort(np.linalg.norm(ball[:, None] - ball[None], axis=2), axis=1)
    with pytest.raises(fingers.Unreadable):
        fingers.Hand(ball, near[:, [0, 1, 2]], np.ones(900), np.array([1., 0, 0]), "L")

    def none(*_):
        raise fingers.Unreadable("a paw")
    monkeypatch.setattr(fingers, "Hand", none)
    before = packs("poseidon")
    made, record = fingers.add(before)
    assert record["bones_added"] == 0 and record["hands"]["R"] == {"fingers": "none", "why": "a paw"}
    (old, was, _, a), (new, now, _, b) = skin(before["lean"]), skin(made["lean"])
    assert was == now and np.array_equal(a, b) and old.doc["nodes"] == new.doc["nodes"]


def test_forearm_and_wrist_meet_a_shaft():
    along, axis = np.array([1., 0, 0]), np.array([0, 0, 1.])
    for shaft in ((0, 1, 0), (0, -1, 0), (.5, .5, .7), (0, 0, 1)):
        shaft = fingers.unit(np.array(shaft, float))
        twist, bend, left = fingers.meet(axis, along, shaft)
        assert left == 0 and np.allclose(bend @ fingers.about(along, twist) @ axis, shaft, atol=1e-6)
    twist, bend, left = fingers.meet(axis, along, along)      # along the forearm: further than a wrist goes
    assert left == pytest.approx(30, abs=1) and fingers.degrees(bend) == pytest.approx(fingers.BEND) and walk.swing(axis, along).shape == (3, 3)


def test_what_he_gives_and_takes_has_weight():
    """Shut and firm before the arm lifts, a wrist that gives in under a heavy thing more than under a light one, fingers that let go one after another, and nothing else moved."""
    before = packs("sun_wukong")
    (light, _), (heavy, _) = (fingers.add(before, w) for w in (0, 1))
    old, files = fingers.File(before["full"]), [fingers.File(m["full"]) for m in (light, heavy)]
    free = old.doc["nodes"][old.doc["scenes"][0]["nodes"][0]]["extras"]["free"]
    turn = lambda f, clip, bone, t: walk.rot(fingers.between(f.track(next(c for c in f.doc["animations"] if c["name"] == clip), f.index[bone], "rotation"), t, f.doc["nodes"][f.index[bone]].get("rotation", (0, 0, 0, 1))))
    away = lambda f, clip, bone, a, b: fingers.degrees(turn(f, clip, bone, a).T @ turn(f, clip, bone, b))
    sinks = lambda f, clip, t: fingers.degrees(turn(old, clip, f"{free}_Hand", t).T @ turn(f, clip, f"{free}_Hand", t))
    for clip in ("GIVE", "TAKE"):
        shut, _, _, lift = fingers.carried(clip, 1)
        assert min(shut(n, lift) for n in FINGERS) > .99
        assert 1 < max(sinks(files[0], clip, t) for t in np.arange(.2, 1.3, .05)) < 5 < 10 < max(sinks(files[1], clip, t) for t in np.arange(.2, 1.3, .05)) < 16
        assert all(sinks(f, clip, t) < .1 for f in files for t in (0, fingers.ENDS)), "he begins and ends as he stands"
        for f in files:
            for bone in old.index:                           # the body, his feet and the hand with the item know nothing of it
                if "Leg" in bone or "Foot" in bone or bone[:2] == "C_":
                    assert all(fingers.degrees(turn(old, clip, bone, t).T @ turn(f, clip, bone, t)) < .05 for t in (.1, .3, .7, 1.1))
    give = files[1]
    assert away(give, "GIVE", f"{free}_UpperArm", .2, fingers.carried("GIVE", 1)[3]) < .5 < 10 < away(give, "GIVE", f"{free}_UpperArm", .2, .6), "the arm waits for the hand"
    gone = {n: next(t for t in np.arange(.38, 1.6, .01) if away(give, "GIVE", f"{free}_{n}1", .38, t) > .5 * away(give, "GIVE", f"{free}_{n}1", .38, 1.15)) for n in FINGERS}
    assert max(gone.values()) < .63, "the parcel is in the air from .5 to .83"
    assert min(next(t for t in np.arange(.5, 1.2, .01) if fingers.carried("TAKE", 1)[0](n, t) > .5) for n in FINGERS[1:]) > .79, "it is all but there before they shut"
    assert gone["Thumb"] < gone["Little"] < gone["Ring"] < gone["Middle"] and gone["Ring"] < gone["Index"]
