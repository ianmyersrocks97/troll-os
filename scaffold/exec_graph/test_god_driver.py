"""The god-maker: stops until the right pictures were looked at, never overwrites a god, keeps off a busy card, and really rigs and packs."""
import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scaffold.adapters_factory.media_3d import sha256_file
from scaffold.exec_graph import god_driver as D
from scaffold.exec_graph import graph as G

make_god = D.make_god
GOD = json.loads((Path(__file__).parent / "examples/god.json").read_text(encoding="utf-8"))
DRIVERS = {"pantheon-3d": D.driver()}
ORDER = {k: v["value"] for k, v in GOD["parameters"].items() if k not in ("seen", "cast")}


@pytest.fixture
def god(tmp_path, monkeypatch):
    """A graph in its own folder, with stages that only leave a file behind."""
    art = tmp_path / "art" / ORDER["body"]
    art.mkdir(parents=True)
    (art / "front.png").write_bytes(b"front")
    monkeypatch.setattr(D, "ART", tmp_path / "art")
    ran = []

    def stage(name, python, job):
        ran.append(name)
        (job / f"{name}.txt").write_text(json.loads((job / "job.json").read_text())["look"])
        (job / "sheet.png").write_bytes(b"sheet")
    monkeypatch.setattr(D, "stage", stage)
    g = json.loads(json.dumps(GOD))
    g["agent"]["sandbox_root"] = str(tmp_path / "run")
    (tmp_path / "run").mkdir()
    return g, ran, tmp_path / "run"


def code(run):
    return sha256_file(run / "steps/n1_pictures/pictures.zip")[:12]


def test_nothing_is_built_before_somebody_looked(god):
    g, ran, run = god
    with pytest.raises(RuntimeError, match="LOOK_AT_THIS"):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", "0" * 12)
    with pytest.raises(RuntimeError, match=code(run)):
        G.run(g, DRIVERS)
    assert ran == ["pictures"]
    G.set_param(g, "seen", code(run))
    assert G.run(g, DRIVERS)["reused"] == ["n1_pictures"]
    assert ran == ["pictures", "meshes", "body", "pack"] and g["status"] == "completed"
    with zipfile.ZipFile(run / "steps/n5_pack/pack.zip") as z:
        assert {"job.json", "pictures.txt", "meshes.txt", "body.txt", "pack.txt"} <= set(z.namelist())


def test_an_old_yes_does_not_cover_new_pictures(god):
    g, ran, run = god
    with pytest.raises(RuntimeError):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", code(run))
    G.run(g, DRIVERS)
    G.set_param(g, "look", "a completely different goddess in red")
    with pytest.raises(RuntimeError, match="LOOK_AT_THIS"):
        G.run(g, DRIVERS)
    assert ran == ["pictures", "meshes", "body", "pack", "pictures"]


@pytest.mark.parametrize("key,bad", [("name", "../zeus"), ("name", "con"), ("item", "a/b"), ("look", "short"), ("look", "a line\nand another line"), ("body", "golem"),
                                     ("body", "poseidon"), ("body", "zeus"), ("kind", "scroll"), ("colour", "red"), ("seed", -1), ("seed", 2**31), ("seen", "yes")])
def test_bad_words_are_refused(god, key, bad):
    g, ran, _ = god
    with pytest.raises(G.GraphError):
        G.set_param(g, key, bad)
        G.run(g, DRIVERS)
    assert not ran


def test_the_24_gods_cannot_be_replaced(god):
    g, ran, _ = god
    G.set_param(g, "name", "zeus")
    with pytest.raises(G.GraphError, match="already exists"):
        G.run(g, DRIVERS)
    assert not ran


def test_the_file_cannot_call_the_card_repeatable(god, tmp_path):
    g, _, run = god
    with pytest.raises(RuntimeError):
        G.run(g, DRIVERS)
    G.set_param(g, "seen", code(run))
    G.run(g, DRIVERS)
    for n in g["nodes"]:
        n["layer3_execution"]["deterministic"] = True
    with pytest.raises(G.GraphError, match="not repeatable"):
        G.Skills(tmp_path / "skills", DRIVERS).crystallize(g, "skill.daedalus.god", "New god", ["make a god"])


def test_a_failed_stage_says_why_and_the_next_run_starts_clean(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "PIPELINE", tmp_path)
    (tmp_path / "make_god.py").write_text("import sys; sys.exit('the graphics card is in use by somebody')")
    job = tmp_path / "step/job"
    job.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="in use by somebody"):
        D.stage("meshes", Path(sys.executable), job)
    (job / "half.glb").write_bytes(b"half")
    assert not list(D._fresh(tmp_path / "step").iterdir())


def test_busy_reads_both_ledger_styles(tmp_path):
    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    at = lambda hours: (now - timedelta(hours=hours)).isoformat()
    rows = [{"ts": at(3), "writer": "done", "action": "job-start"}, {"ts": at(2), "writer": "done", "action": "job-done"},
            {"ts": at(1), "writer": "old style", "action": "job-start"}, {"ts": at(1).replace("+00:00", "Z"), "agent": "new style", "event": "job-start"},
            {"ts": at(9), "writer": "forgot to end", "action": "job-start"}, {"ts": at(1), "agent": "talker", "event": "note"}]
    ledger = tmp_path / "ledger.ndjson"
    ledger.write_text("not json\n[1]\n" + "\n".join(map(json.dumps, rows)))
    assert make_god.busy(ledger, now) == ["new style", "old style"]


def test_busy_counts_servers_apart_from_jobs_and_survives_odd_times(tmp_path):
    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    at = lambda hours: (now - timedelta(hours=hours)).isoformat()
    local = (now - timedelta(hours=1)).astimezone().replace(tzinfo=None).isoformat()
    rows = [{"ts": at(2), "agent": "a", "event": "start"}, {"ts": at(1), "agent": "a", "event": "job-done"}, {"ts": local, "agent": "no zone", "event": "job-start"},
            {"agent": "no time", "event": "job-start"}, {"ts": 5, "agent": "number", "event": "job-start"}]
    ledger = tmp_path / "ledger.ndjson"
    assert make_god.busy(ledger, now) == []
    ledger.write_text("\n".join(map(json.dumps, rows)))
    assert make_god.busy(ledger, now) == ["a", "no zone"]


def test_every_kind_is_lent_only_by_gods_who_hold_it():
    gods = json.loads((D.PIPELINE / "gods.json").read_text("utf8"))
    offered = GOD["parameters"]
    assert offered["kind"]["constraints"]["options"] == list(make_god.HOLDS)
    lenders = list(dict.fromkeys(b for _, bodies in make_god.HOLDS.values() for b in bodies))
    assert offered["body"]["constraints"]["options"] == lenders
    plain = set(gods["brigid"]["joints"])
    for body in lenders:
        assert set(gods[body]["joints"]) == plain and "violet_skin" not in gods[body], body
    assert make_god.check(ORDER) == ORDER
    assert make_god.check({k: v for k, v in ORDER.items() if k != "back"})      # orders from before there was such a line


def test_who_lends_a_pose_for_another_gods_grip_stands_as_that_god_does():
    gods = json.loads((D.PIPELINE / "gods.json").read_text("utf8"))
    for (body, kind), hands in make_god.HANDS.items():
        lenders = make_god.HOLDS[kind][1]
        assert body in lenders and hands in lenders and (hands, kind) not in make_god.HANDS
        a, b = gods[body]["joints"], gods[hands]["joints"]
        assert all(abs(x - y) <= .04 for k in ("shoulder", "elbow", "wrist", "hip", "knee") for x, y in zip(a[k], b[k])), body      # in body heights


def test_a_woman_is_lent_a_womans_body_where_there_is_one():
    woman, man = "Testa, a tall woman in a red gown", "Testo, a tall man who serves the goddess"
    order = {**ORDER, "look": woman, "kind": "sceptre", "body": "gaia"}
    assert make_god.check(order) and make_god.check({**order, "look": man, "body": "hermes"})
    for kind, body, says in (("sceptre", "hermes", "gaia"), ("orb", "atlas", "gaia"), ("pen", "daedalus", "brigid"), ("staff", "sun_wukong", "athena or hera")):
        with pytest.raises(ValueError, match=says):
            make_god.check({**order, "kind": kind, "body": body})
    assert make_god.check({**order, "kind": "hammer", "body": "hephaestus"})      # no woman holds one


BEAST = json.loads((Path(__file__).parent / "examples/animal.json").read_text(encoding="utf-8"))
BEAST_ORDER = {k: v["value"] for k, v in BEAST["parameters"].items() if k not in ("seen", "cast")}


@pytest.mark.parametrize("change", [{"name": "../out"}, {"name": "zeus"}, {"animal": "Ice, wolf!"}, {"look": "short"}, {"look": "a large grey horse rearing on its hind legs"}, {"look": "a brown bear with open mouth and white teeth"},
                                    {"colour": "red"}, {"seed": -1}, {"seed": True}, {"body": "gaia"}, {"look": None}])
def test_a_bad_animal_order_is_refused(change):
    with pytest.raises(G.GraphError):
        D._order({**BEAST_ORDER, **change}, make_god.check_animal)


def test_animal_and_god_orders_are_never_mixed_up(tmp_path):
    assert make_god.check_animal(BEAST_ORDER) == BEAST_ORDER
    assert make_god.check_animal({**BEAST_ORDER, "look": "a grey horse, white socks on its hind legs, a stripe running along the back"})
    for order, rule in ((ORDER, make_god.check_animal), (BEAST_ORDER, make_god.check), ([1], make_god.check_animal), ({}, make_god.check_animal)):
        with pytest.raises(ValueError):
            rule(order)
    (tmp_path / "job.json").write_text(json.dumps(ORDER))
    done = subprocess.run([sys.executable, "-B", str(D.PIPELINE / "make_god.py"), "animal", str(tmp_path)], capture_output=True, text=True)
    assert done.returncode == 1 and "exactly" in done.stderr


def test_an_animal_graph_stops_until_somebody_looked(god):
    _, ran, run = god
    g = json.loads(json.dumps(BEAST))
    g["agent"]["sandbox_root"] = str(run)
    with pytest.raises(RuntimeError, match="LOOK_AT_THIS"):
        G.run(g, DRIVERS)
    assert ran == ["animal"]
    g["parameters"]["seen"]["value"] = code(run)
    G.run(g, DRIVERS)
    assert ran == ["animal", "animal_mesh", "animal_body"] and g["status"] == "completed" and (run / "steps/n4_body/LOOK_AT_THIS.png").exists()


def test_a_refused_animal_mesh_can_still_be_looked_at(god, tmp_path, monkeypatch):
    source = zipped(tmp_path / "mesh.zip", {"job.json": json.dumps(BEAST_ORDER), "sheet.png": "the pictures"})

    def refuse(name, python, job):
        assert not (job / "sheet.png").exists()
        (job / "sheet.png").write_bytes(b"five feet")
        raise RuntimeError("five feet on the floor")
    monkeypatch.setattr(D, "stage", refuse)
    out = tmp_path / "step"
    out.mkdir()
    with pytest.raises(RuntimeError, match="five feet"):
        DRIVERS["pantheon-3d"]["rig_animal"].fn({}, [source], out)
    assert (out / "LOOK_AT_THIS.png").read_bytes() == b"five feet" and not list(out.glob("*.zip"))
    with pytest.raises(G.GraphError):
        DRIVERS["pantheon-3d"]["rig_animal"].fn({}, [zipped(tmp_path / "god.zip", {"job.json": json.dumps(ORDER)})], out)


def test_an_animal_is_painted_from_the_side_first_and_a_god_gets_his_own_back(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(D.PIPELINE))
    import generate_gods as gg
    from PIL import Image
    from test_views import drawn
    asked, seen = [], {}

    def edit(prompt, images, *_):
        """A grey picture whose outline is that of the view it was asked for; a repainted part comes back plain."""
        asked.append((prompt, images))
        made = tmp_path / f"{len(asked)}.png"
        view = next((v for v, p in make_god.words(BEAST_ORDER)["views"].items() if p == prompt), None)
        picture = Image.new("RGB", (64, 82), "grey")
        if view:
            outline = drawn(view)
            picture = Image.composite(Image.new("RGB", outline.size, "navy"), Image.new("RGB", outline.size, "grey"), outline)
        picture.save(made)
        return made

    def mask(name):                                      # what is not grey
        made = tmp_path / f"mask_{len(seen)}_{name}"
        seen[name] = made
        Image.open(up[name]).convert("RGB").getchannel("R").point(lambda v: 255 * (v < 64)).save(made)
        return made
    up = {}
    for name, new in (("edit", edit), ("mask", mask), ("upload", lambda path, name: up.update({name: path}) or name), ("COORDINATION", tmp_path / "none"), ("GODS", None), ("REFS", None), ("WORK", None), ("TURN", None), ("STAGES", None), ("SERVED", [make_god.PAINTER]),
                      ("main", lambda: [gg.STAGES[sys.argv[1]](n, s, 1, False) for n, s in gg.GODS.items()])):
        monkeypatch.setattr(gg, name, new)
    monkeypatch.setattr(sys, "argv", [])
    beast = tmp_path / "beast"
    beast.mkdir()
    (beast / "gods.json").write_text(json.dumps({"mossback": {"animal": BEAST_ORDER["animal"], "look": BEAST_ORDER["look"]}}))
    monkeypatch.setattr("views.wrong", lambda bad: [])   # the plain patches of this painter are no eyes and no fur: test_views.py judges sets
    make_god.animal(BEAST_ORDER, beast)
    n = make_god.TRIES
    assert [i for _, i in asked[:3 * n]] == [[]] * n + [["mossback_left.png"]] * n + [["mossback_left.png", "mossback_front.png"]] * n
    assert all(make_god.STANCE in p and BEAST_ORDER["look"] in p and BEAST_ORDER["animal"] in p for p, _ in asked[:3 * n])
    assert [("eye " in p, "eyes " in p) for p, _ in asked[-2:]][0][0] and all(i == ["mossback_part.png"] for _, i in asked[3 * n:]) and (beast / "views.json").exists()
    assert (beast / "sheet.png").exists()
    asked.clear()
    root = tmp_path / "god"
    (root / "refs" / ORDER["name"]).mkdir(parents=True)
    (root / "gods.json").write_text(json.dumps({ORDER["name"]: {"crops": {}, "look": ORDER["look"], "items": {}}}))
    Image.new("RGB", (64, 82), "grey").save(root / "refs" / ORDER["name"] / "front.png")
    make_god.on_card(ORDER, root, "pictures")
    assert [ORDER["back"] in p for p, _ in asked] == [False, True] and len(json.loads((root / "words.json").read_text("utf8"))["views"]) == 3
    monkeypatch.setattr(gg, "SERVED", ["another-painter.safetensors"])
    (root / "refs" / ORDER["name"] / "left.png").unlink()
    with pytest.raises(RuntimeError, match="another-painter"):
        make_god.on_card(ORDER, root, "pictures")


def zipped(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


@pytest.mark.parametrize("change", [{"name": "../../out"}, {"item": "C:/out"}, {"name": "zeus"}, {"body": "zeus"}, {"extra": 1}])
def test_a_later_step_checks_the_order_again(god, tmp_path, change):
    _, ran, _ = god
    source = zipped(tmp_path / "bad.zip", {"job.json": json.dumps({**ORDER, **change})})
    (tmp_path / "step").mkdir()
    for step in ("build_meshes", "rig_body", "pack_god"):
        with pytest.raises(G.GraphError):
            DRIVERS["pantheon-3d"][step].fn({}, [source], tmp_path / "step")
    assert not ran


def test_another_mesh_comes_from_the_same_pictures(god, tmp_path):
    source = zipped(tmp_path / "ok.zip", {"job.json": json.dumps(ORDER)})
    build = DRIVERS["pantheon-3d"]["build_meshes"].fn
    for cast, there in ((0, False), (2, True)):
        out = tmp_path / str(cast)
        out.mkdir()
        build({"cast": cast}, [source], out)
        assert (out / "job/cast.json").exists() is there and json.loads((out / "job/job.json").read_text()) == ORDER
    for wrong in ({"cast": -1}, {"cast": "2"}, {"cast": True}, {"name": "x"}):
        with pytest.raises(G.GraphError):
            build(wrong, [source], tmp_path / "0")
    with pytest.raises(G.GraphError):
        DRIVERS["pantheon-3d"]["rig_body"].fn({"cast": 1}, [source], tmp_path / "0")


def test_a_crafted_zip_stays_in_its_folder(god, tmp_path):
    _, ran, _ = god
    out = tmp_path / "deep/step"
    out.mkdir(parents=True)
    source = zipped(tmp_path / "bad.zip", {"job.json": json.dumps(ORDER), "../../escaped.txt": "x", "/escaped.txt": "x", "C:/escaped.txt": "x"})
    DRIVERS["pantheon-3d"]["build_meshes"].fn({}, [source], out)
    assert ran == ["meshes"]
    assert not [p for p in tmp_path.rglob("escaped.txt") if out / "job" not in p.parents] and not Path("C:/escaped.txt").exists()


def test_a_stage_refuses_a_bad_order_by_itself(tmp_path):
    (tmp_path / "job.json").write_text(json.dumps({**ORDER, "name": "../out"}))
    done = subprocess.run([sys.executable, "-B", str(D.PIPELINE / "make_god.py"), "meshes", str(tmp_path)], capture_output=True, text=True)
    assert done.returncode == 1 and "name is not allowed" in done.stderr and [p.name for p in tmp_path.iterdir()] == ["job.json"]


def test_a_failed_try_leaves_nothing_that_looks_new(god, tmp_path, monkeypatch):
    out = tmp_path / "step"
    out.mkdir()
    for name in ("pictures.zip", "LOOK_AT_THIS.png"):
        (out / name).write_bytes(b"old")
    def fail(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(D, "stage", fail)
    with pytest.raises(RuntimeError):
        D.pictures(ORDER, [], out)
    assert [p.name for p in out.iterdir()] == ["job"]


def test_ctrl_c_waits_for_the_stage_to_clean_up(tmp_path, monkeypatch):
    waits = []

    class Process:
        def __init__(self, *_, **__): pass

        def wait(self):
            waits.append(1)
            if len(waits) < 3:
                raise KeyboardInterrupt
            return 1
    monkeypatch.setattr(D.subprocess, "Popen", Process)
    (tmp_path / "job").mkdir()
    with pytest.raises(KeyboardInterrupt):
        D.stage("meshes", Path(sys.executable), tmp_path / "job")
    assert len(waits) == 3


@pytest.fixture
def card(tmp_path, monkeypatch):
    """generate_gods.main() with every touch of the card, LM Studio and the ledger written down instead of done."""
    monkeypatch.syspath_prepend(str(D.PIPELINE))
    import generate_gods as gg
    did, on, state = [], {}, tmp_path / "state.json"      # on: what else happens at a step, as a list of calls for its 1st, 2nd... time

    def step(name, result=None):
        def run(*_, **__):
            did.append(name)
            if on.get(name):
                on[name].pop(0)()
            return result
        return run

    @contextlib.contextmanager
    def lock(_):
        step("lock")()
        yield
        did.append("unlock")
    monkeypatch.setattr(gg.vram_swap, "_check_lanes", step("lanes"))
    monkeypatch.setattr(gg.vram_swap, "_check_priority", lambda: None)
    monkeypatch.setattr(gg.lane.big_model, "port_open", lambda _: False)
    monkeypatch.setattr(gg.lane.big_model, "restore_everyday", step("restore"))
    monkeypatch.setattr(gg, "drop_reloaded_model", step("drop", True))
    monkeypatch.setattr(gg.lane, "_lock", lock)
    monkeypatch.setattr(gg.lane, "_state_path", lambda _: state)
    monkeypatch.setattr(gg.lane, "_start", step("start"))
    monkeypatch.setattr(gg.lane, "_stop", step("stop"))
    monkeypatch.setattr(gg.lane, "ENGINES", dict(gg.lane.ENGINES))
    monkeypatch.setattr(gg.lane, "_verify", gg.lane._verify)
    monkeypatch.setattr(gg.lane, "COMFY", gg.lane.COMFY)
    monkeypatch.setattr(gg, "say", lambda event, detail: did.append((event, detail)))
    monkeypatch.setattr(gg, "GODS", {"testa": {}})
    monkeypatch.setattr(gg, "STAGES", {"meshes": step("work")})
    monkeypatch.setattr(sys, "argv", ["generate_gods.py", "meshes", "--god", "testa"])
    before = signal.getsignal(signal.SIGINT)
    yield gg, did, on, state
    assert signal.getsignal(signal.SIGINT) is before and did[-1][0] == "job-done"


def fails(text):
    def run():
        raise RuntimeError(text)
    return run


def nothing():
    pass


def ctrl_c():
    signal.raise_signal(signal.SIGINT)


@pytest.mark.parametrize("step", ["lock", "lanes"])
def test_a_refused_card_is_left_alone(card, step):
    gg, did, on, _ = card
    on[step] = [fails("somebody is on it")]
    with pytest.raises(RuntimeError, match="somebody"):
        gg.main()
    assert not {"drop", "start", "stop", "restore"} & set(did[1:-1]) and did[-1][1].endswith("nothing was started")


def test_a_failed_start_puts_the_model_back_before_it_lets_go(card):
    gg, did, on, _ = card
    on["start"] = [fails("no")]
    with pytest.raises(RuntimeError, match="no"):
        gg.main()
    assert did[1:-1] == ["lock", "lanes", "drop", "start", "restore"]


@pytest.mark.parametrize("trouble,code", [(nothing, 0), (fails("bad mesh"), 1), (fails("memory commit"), 0)])
def test_the_card_is_given_back_once_for_every_start(card, trouble, code):
    gg, did, on, _ = card
    on["work"] = [trouble]
    with pytest.raises(SystemExit) as end:
        gg.main()
    assert end.value.code == code and did.count("start") == did.count("stop") and did[-3:-1] == ["stop", "unlock"] and "restored" in did[-1][1]


def test_a_failed_restart_ends_the_batch_and_stops_nobody_else(card):
    gg, did, on, _ = card
    on["work"], on["lanes"] = [fails("memory commit")], [nothing, fails("somebody is on it")]
    with pytest.raises(RuntimeError, match="somebody"):
        gg.main()
    assert did.count("stop") == 1 and did.count("work") == 1 and "restored" in did[-1][1]


@pytest.mark.parametrize("restart", [False, True])
def test_a_start_that_could_not_be_undone_is_not_called_clean(card, restart):
    gg, did, on, state = card
    def stuck():
        state.write_text("{}")
        raise RuntimeError("something is still on it")
    on["work"], on["start"] = [fails("memory commit")], [nothing, stuck] if restart else [stuck]
    with pytest.raises(gg.NotClean, match="still on it"):
        gg.main()
    assert "NOT CLEAN" in did[-1][1]


def test_a_card_that_could_not_be_given_back_is_not_called_clean(card):
    gg, did, on, _ = card
    on["stop"] = [fails("stuck")]
    with pytest.raises(RuntimeError, match="stuck"):
        gg.main()
    assert "NOT CLEAN" in did[-1][1]


def test_ctrl_c_at_work_gives_the_card_back_even_when_pressed_again_and_lm_studio_is_gone(card):
    gg, did, on, _ = card
    on["work"], on["stop"], on["drop"] = [ctrl_c], [ctrl_c], [nothing, fails("lms is gone")]
    with pytest.raises(KeyboardInterrupt):
        gg.main()
    assert did[-3:-1] == ["stop", "unlock"] and "restored" in did[-1][1]


def test_ctrl_c_while_the_engine_starts_counts_once_it_can_be_undone(card):
    gg, did, on, _ = card
    on["start"] = [ctrl_c]
    with pytest.raises(KeyboardInterrupt):
        gg.main()
    assert "work" not in did and did[-3:-1] == ["stop", "unlock"]


@pytest.mark.skipif(os.name != "nt", reason="Windows sends Ctrl-C to the whole console")
def test_a_real_ctrl_c_does_not_reach_lms(tmp_path):
    script = tmp_path / "press.py"
    script.write_text("""
import ctypes, signal, subprocess, sys, threading
from scaffold.gateway import vram_swap
k = ctypes.windll.kernel32
k.SetConsoleCtrlHandler(None, False)
signal.signal(signal.SIGINT, lambda *_: None)
press = lambda: threading.Timer(1.5, k.GenerateConsoleCtrlEvent, (0, 0)).start()
vram_swap._lms_or_raise = lambda: sys.executable
nap = ("-c", "import time; time.sleep(3); print('done')")
press(); print(vram_swap._run_lms(*nap))
press(); print(subprocess.run([sys.executable, *nap], capture_output=True).returncode != 0)      # so the key press was real
""")
    done = subprocess.run([sys.executable, "-B", str(script)], capture_output=True, text=True, cwd=D.PIPELINE.parents[1], creationflags=subprocess.CREATE_NO_WINDOW,
                          env={**os.environ, "PYTHONPATH": str(D.PIPELINE.parents[1])})
    assert done.stdout.split() == ["done", "True"], done.stderr


def test_on_card_starts_nothing_while_somebody_is_busy(card, tmp_path, monkeypatch):
    gg, did, *_ = card
    monkeypatch.setattr(gg, "COORDINATION", tmp_path / "ledger.ndjson")
    gg.COORDINATION.write_text(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "agent": "modly", "event": "job-start"}))
    monkeypatch.setitem(sys.modules, "generate_gods", gg)
    with pytest.raises(SystemExit, match="modly"):
        make_god.on_card(ORDER, tmp_path, "meshes")
    assert not did
    did.append(("job-done", ""))                         # what the fixture looks for after a real run


@pytest.mark.skipif(not os.environ.get("HIVE_GOD_REAL"), reason="set HIVE_GOD_REAL to a folder with work/<god> and assets: a real rig, face and pack, some minutes")
def test_real_rig_face_and_pack_from_a_finished_mesh(tmp_path):
    """Everything after the card, on Hera's own mesh and scepter under other names."""
    source, job = Path(os.environ["HIVE_GOD_REAL"]), tmp_path / "in/job"
    art, work = source / "assets/pantheon_refs/hera", source / "pipelines/pantheon_3d/work/hera"
    order = {**ORDER, "name": "testa"}
    (job / "refs/testa").mkdir(parents=True)
    (job / "work/testa/items").mkdir(parents=True)
    shutil.copy(art / "front.png", job / "refs/testa/front.png")
    shutil.copy(work / "mesh.glb", job / "work/testa/mesh.glb")
    shutil.copy(work / "items/scepter.glb", job / f"work/testa/items/{order['item']}.glb")
    (job / "job.json").write_text(json.dumps(order))
    start, body, pack = D._zip(job, tmp_path / "in/approved.zip"), tmp_path / "body", tmp_path / "pack"
    body.mkdir(), pack.mkdir()
    done = DRIVERS["pantheon-3d"]["pack_god"].fn({}, [DRIVERS["pantheon-3d"]["rig_body"].fn({}, [start], body)], pack)
    with zipfile.ZipFile(done) as z:
        pins = json.loads(z.read("pins.json"))
        assert set(pins) == {"testa.glb", "testa-lean.glb"} and all(len(z.read(k)) == p["bytes"] for k, p in pins.items())


def test_a_shoe_follows_one_leg_and_a_borrowed_arm_mark_finds_the_arm(monkeypatch):
    """Both seen on Selene: half a sandal stayed on the floor with the other foot, and Hera's wrist mark lay just above her wrist."""
    import types

    import numpy as np
    vectors = types.ModuleType("mathutils")
    vectors.Vector = tuple
    monkeypatch.setitem(sys.modules, "mathutils", vectors)
    monkeypatch.syspath_prepend(str(Path(make_god.__file__).parent / "blender"))
    monkeypatch.delitem(sys.modules, "skeleton", raising=False)
    import skeleton
    at = {n: np.array([0, 0, z]) for n, z in zip(skeleton.NAMES[:6], (1, 1.1, 1.25, 1.4, 1.55, 1.65))}
    for s, sign in (("L", 1), ("R", -1)):
        for n, x, z in (("Shoulder", .05, 1.5), ("UpperArm", .2, 1.5), ("LowerArm", .4, 1.25), ("Hand", .55, 1.05), ("UpperLeg", .1, .93), ("LowerLeg", .114, .51), ("Foot", .123, .114), ("ToeBase", .142, .04)):
            at[f"{s}_{n}"] = np.array([sign * x, -.1 if n == "ToeBase" else 0, z])
    inner = np.array([[.06, 0, .02], [-.06, 0, .02], [0, 0, .4]])              # inner side of each sandal, cloth between the shins
    table = skeleton.weights(inner, np.empty((0, 2), int), at, {s: np.array([.08, .08]) for s in "LR"}, 1.9)
    side = [table[:, [i for i, n in enumerate(skeleton.NAMES) if n.startswith(s)]].sum(1) for s in ("L_", "R_")]
    assert side[0][0] > .95 and side[1][1] > .95 and abs(side[0][2] - side[1][2]) < .05

    def arm(low, high):
        return types.SimpleNamespace(ray_cast=lambda origin, _: (origin if low < origin[2] < high else None,))
    assert abs(skeleton.onto_arm(arm(.48, .52), .3, .53, 1) - .5) < .005        # just above it: moved to its middle
    assert skeleton.onto_arm(arm(0, 1), .3, .53, 1) == .53                      # no edge in sight: left alone
    assert skeleton.onto_arm(arm(2, 3), .3, .53, 1) == .53                      # nothing there: the error further on says so
    leg = lambda low, high: types.SimpleNamespace(ray_cast=lambda o, d: ((0, 0, 0) if low < o[0] < high else None, None, None, None))
    assert abs(skeleton.onto_leg(leg(.03, .066), .075, .06, 1) - .048) < .003  # beside it, as on Bastet: moved to its middle
    assert skeleton.onto_leg(leg(0, 1), .075, .06, 1) == .075 == skeleton.onto_leg(leg(2, 3), .075, .06, 1)


def test_the_head_window_past_the_top_edge_is_backdrop(tmp_path, monkeypatch):
    """A tall crown puts it there; black was then taken for the backdrop, and the real one was painted on the crown."""
    from PIL import Image

    monkeypatch.syspath_prepend(str(Path(make_god.__file__).parent))
    import generate_gods
    page = Image.new("RGB", (400, 800), (170, 171, 172))
    page.paste((200, 30, 30), (120, 10, 280, 790))
    page.save(tmp_path / "front.png")
    generate_gods.head_crop(tmp_path / "front.png", tmp_path / "head.png")
    assert Image.open(tmp_path / "head.png").getpixel((512, 2)) == (170, 171, 172)


def test_a_blind_portrait_gets_two_pupils_and_a_good_one_stays_as_it_is(monkeypatch):
    """Selene was painted with pale violet eyes and nothing in them."""
    import types

    import numpy as np
    from PIL import Image, ImageDraw
    for name, has in (("mediapipe", {}), ("mediapipe.tasks", {}), ("mediapipe.tasks.python", {"BaseOptions": None, "vision": None})):      # only main() needs the finder
        module = types.ModuleType(name)
        module.__dict__.update(has)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(sys.modules, "face_marks", raising=False)
    monkeypatch.syspath_prepend(str(Path(make_god.__file__).parent))
    import face_marks
    spots = {468: (160, 200), 473: (240, 200)}
    marks = face_marks.by_hand({"eye": [.1, .5, .05, .025], "nose": .6, "brow": .4, "mouth": [.7, .05], "chin": .8, "side": .2}) * 400
    for first, (x, y) in spots.items():
        marks[first:first + 5] = [(x, y), (x + 9, y), (x, y - 9), (x - 9, y), (x, y + 9)]

    def portrait(iris=(170, 140, 210), pupil=None, light=False, skin=(225, 190, 170), only=(468, 473)):
        page = Image.new("RGB", (400, 400), skin)
        for first in only:
            x, y = spots[first]
            for size, colour in ((9, iris), (4, pupil)):
                if colour:
                    ImageDraw.Draw(page).ellipse((x - size, y - size, x + size, y + size), fill=colour)
            if light:
                ImageDraw.Draw(page).ellipse((x - 3, y - 3, x, y), fill="white")
        return page

    blind = portrait()
    done, drawn = face_marks.draw_eyes(blind, marks)
    assert drawn and all(sum(done.getpixel((x + 1, y + 1))) < 120 for x, y in spots.values())
    assert np.array_equal(np.asarray(done)[:185], np.asarray(blind)[:185]) and np.array_equal(np.asarray(done)[215:], np.asarray(blind)[215:])
    ring = done.getpixel((166, 203))
    assert ring[2] > ring[1] and ring[2] > ring[0]                      # still violet
    patch = portrait(only=(468,))
    ImageDraw.Draw(patch).rectangle((215, 180, 265, 220), fill=(60, 45, 40))
    shut, edge, tilted = marks.copy(), marks.copy(), marks.copy()
    shut[[i for lid in face_marks.EYES["L"] for i in lid], 1] = 200
    edge[473:478, 0] += 170
    tilted[473:478, 1] += 40
    for what, page, places in (("drawn before", done, marks), ("a pupil and a spot of light", portrait((90, 130, 200), (12, 10, 14), True), marks),
                               ("dark brown", portrait((55, 38, 28), (30, 25, 22), True), marks), ("one good eye beside a patch", patch, marks),
                               ("painted lids", portrait((222, 186, 167)), marks), ("shut", blind, shut), ("at the edge", blind, edge), ("tilted", blind, tilted),
                               ("glowing on purpose", portrait((250, 240, 100), skin=(70, 60, 82)), marks)):
        same, drawn = face_marks.draw_eyes(page, places)
        assert not drawn and np.array_equal(np.asarray(same), np.asarray(page)), what


def test_the_body_step_stops_without_the_faces_environment(tmp_path, monkeypatch):
    import types
    monkeypatch.syspath_prepend(str(Path(make_god.__file__).parent))
    import generate_gods
    finish = types.ModuleType("finish")
    finish.build = lambda *a: ((tmp_path / "work/testa/shots").mkdir(parents=True, exist_ok=True), (tmp_path / "work/testa/shots/face.png").write_bytes(b""))
    monkeypatch.setitem(sys.modules, "finish", finish)
    for name in ("REFS", "WORK"):
        monkeypatch.setattr(generate_gods, name, None)
    monkeypatch.setattr(generate_gods, "face", lambda *a: None)
    order = {**ORDER, "name": "testa"}
    (tmp_path / "gods.json").write_text(json.dumps({"testa": {"height": 1.8, "items": {order["item"]: {"length": 1}}}}))
    for value, says in ((None, "HIVE_PANTHEON_FACES"), (sys.executable, "eyes")):              # not set; and a Python without the face finder
        monkeypatch.delenv("HIVE_PANTHEON_FACES", raising=False) if value is None else monkeypatch.setenv("HIVE_PANTHEON_FACES", value)
        with pytest.raises(SystemExit, match=says):
            make_god.body(order, tmp_path)


def test_the_face_moves_onto_the_mesh_only_when_eyes_nose_and_mouth_agree():
    picture = [(10, 10), (30, 10), (20, 20), (20, 30)]
    assert make_god.shift([(x + 2, y + 45) for x, y in picture], picture) == (2, 45)
    assert make_god.shift([(12, 55), (32, 55), (22, 65), (60, 75)], picture) == (0, 0)


def test_a_strap_on_one_side_does_not_push_the_shaft_out_of_the_fist():
    np = pytest.importorskip("numpy")
    ring = np.array([(x, 0, z) for x in (-.02, .02) for z in (-.02, .02)])
    rows = np.concatenate([ring + (-.03, y, .01) for y in np.linspace(0, 2, 41)] + [[(.05, .2, .03)]]).astype("<f4")
    blob = rows.tobytes()
    text = json.dumps({"meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], "bufferViews": [{"buffer": 0, "byteLength": len(blob)}],
                       "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(rows), "type": "VEC3", "min": [0, 0, 0], "max": [0, 0, 0]}]}).encode()
    text += b" " * (-len(text) % 4)
    glb = b"glTF\x02\0\0\0" + (28 + len(text) + len(blob)).to_bytes(4, "little") + len(text).to_bytes(4, "little") + b"JSON" + text + len(blob).to_bytes(4, "little") + b"BIN\0" + blob
    out = make_god.shaft_in_the_fist(glb, 1.25)
    moved = np.frombuffer(out[-len(blob):], "<f4").reshape(-1, 3)
    assert np.allclose(moved, rows - (-.03, 0, .01), atol=1e-6) and int.from_bytes(out[8:12], "little") == len(out)
    assert make_god.shaft_in_the_fist(glb, 9) == glb


def test_one_sided_changes_the_first_material_and_nothing_else():
    text, rest = b'{"materials":[{"doubleSided":true},{"doubleSided":true}]} ', b"\x04\x00\x00\x00BIN\x00abcd"
    text += b" " * (-len(text) % 4)
    out = make_god.one_sided(b"glTF\x02\x00\x00\x00" + (20 + len(text + rest)).to_bytes(4, "little") + len(text).to_bytes(4, "little") + b"JSON" + text + rest)
    long = int.from_bytes(out[12:16], "little")
    assert int.from_bytes(out[8:12], "little") == len(out) and long % 4 == 0 and out[20 + long:] == rest
    assert [m["doubleSided"] for m in json.loads(out[20:20 + long])["materials"]] == [False, True]


def test_marks_hold_only_what_the_stages_read():
    for name, marks in make_god.MARKS.items():
        assert set(marks) <= {"robe", "one_sided", "joints", "views", "face", "mend_back"}, name
        assert set(marks.get("views", ["front"])) <= set(make_god.VIEWS), name


def test_a_wish_becomes_an_order_by_the_drivers_own_rule():
    """The whole question must fit the router's limit, also when the first answer pairs an item with a god who does not hold it."""
    import httpx

    from scaffold.v4_runtime.intent_planner import IntentPlanner
    from scaffold.v4_runtime.router import DirectRouter
    good, asked = {**ORDER, "name": "testa"}, []
    long = {**good, "look": (good["look"] + ", red cloth" * 60)[:595], "back": (good["back"] + ", red cloth" * 60)[:300]}
    left = [{k: v for k, v in o.items() if k not in ("head", "wrong")} for o in ({**long, "kind": "harp"}, {**good, "name": "zeus"}, good)]

    def answer(request):
        asked.append(json.loads(request.content)["messages"][0]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(left.pop(0))}}]})
    out = IntentPlanner(DirectRouter(transport=httpx.MockTransport(answer)), DRIVERS).fill("Make me Testa. " * 10, GOD, data_class="P1", check=D._order, guide=D.GUIDE, leave=("seen", "cast", "head", "wrong"))      # as creation.py asks
    assert out["status"] == "planned" and out["order"] == {k: v for k, v in good.items() if k not in ("head", "wrong")} and out["graph"]["parameters"]["seen"]["value"] == ""
    assert "does not hold a harp" in asked[1] and "already exists" in asked[2]


@pytest.mark.parametrize("ends,found", [(.1, .1), (.17, .17), (.35, None)])
def test_a_long_robe_is_found_by_the_gap_between_the_feet(ends, found):
    import numpy as np

    def tube(x, wide, low, high):                        # a square pipe, two metres tall god
        ring = [(x - wide, -wide), (x + wide, -wide), (x + wide, wide), (x - wide, wide)]
        heights = np.arange(low, high + .001, .01)
        points = [(a * 2, y * 2, b * 2) for y in heights for a, b in ring]
        faces = [t for i in range(len(heights) - 1) for k in range(4) for a, b in [(4 * i + k, 4 * i + (k + 1) % 4)] for t in ((a, b, a + 4), (b, b + 4, a + 4))]
        return np.array(points), np.array(faces)
    parts, points, triangles = [tube(.07, .03, 0, .5), tube(-.07, .03, 0, .5), tube(0, .12, ends, 1)], [], []
    for p, t in parts:
        triangles.append(t + sum(map(len, points)))
        points.append(p)
    got = make_god.hem(np.concatenate(points), np.concatenate(triangles))
    assert got is None if found is None else abs(got - found) < .012


@pytest.fixture
def photo(tmp_path, monkeypatch):
    """A library with one photograph; change(...) rewrites its source.json."""
    folder = tmp_path / "library/lyre-1"
    folder.mkdir(parents=True)
    (folder / "p.jpg").write_bytes(b"a photograph")
    source = {"what": "lyre", "museum": "A museum", "object": "1", "page": "https://museum.example/1", "licence": "CC0", "file": "p.jpg", "sha256": hashlib.sha256(b"a photograph").hexdigest(), "shows": ["seven strings"]}

    def change(**new):
        (folder / "source.json").write_text(json.dumps({k: v for k, v in {**source, **new}.items() if v is not None}))
    change()
    monkeypatch.setattr(make_god, "REFERENCES", tmp_path / "library")
    return change


def test_an_order_may_carry_a_photograph_and_without_one_the_words_are_as_before(photo):
    plain = make_god.words(ORDER)
    old = make_god.words({k: v for k, v in ORDER.items() if not k.endswith("_picture") and k != "legs"})
    assert plain == old and "photograph" not in json.dumps(plain)
    order = make_god.check({**ORDER, "item_picture": "lyre-1"})
    said = make_god.words(order)
    assert "museum photograph of a real lyre" in said["item"] and said["views"] == plain["views"]
    both = make_god.words({**order, "look_picture": "lyre-1"})["views"]
    assert "second reference image is a museum photograph" in both["front"] and both["left"] == plain["views"]["left"]
    beast = make_god.words(make_god.check_animal({**BEAST_ORDER, "look_picture": "lyre-1"}))["views"]
    assert "museum photograph" in beast["left"] and "museum photograph" not in beast["front"]


@pytest.mark.parametrize("new,says", [({"licence": None}, "source.json needs"), ({"licence": "CC-BY-NC"}, "licence"), ({"page": "somewhere"}, "licence"), ({"sha256": "0" * 64}, "not the one"),
                                      ({"file": "gone.jpg"}, "missing"), ({"file": "../lyre-1/gone.jpg"}, "missing"), ({"shows": "text"}, "source.json needs")])
def test_a_photograph_without_licence_or_with_another_hash_is_refused(photo, new, says):
    photo(**new)
    with pytest.raises(ValueError, match=says):
        make_god.check({**ORDER, "item_picture": "lyre-1"})


@pytest.mark.parametrize("name", ["nowhere", "../library/lyre-1", "C:/x", "LYRE"])
def test_a_photograph_comes_from_the_library_only(photo, name):
    for rule, order in ((make_god.check, {**ORDER, "item_picture": name}), (make_god.check_animal, {**BEAST_ORDER, "look_picture": name})):
        with pytest.raises(ValueError):
            rule(order)


def test_only_the_head_is_an_animals_and_nobody_gets_trousers_they_never_wore():
    head = "Testa, a goddess, slender woman, the whole head is that of a real lioness with golden fur, fur ending at the top of the neck, warm brown skin, long white linen dress"
    order = {**ORDER, "look": head, "back": "golden fur on the back of the head, long white linen dress"}
    assert all("human hands with five fingers" in v for v in make_god.words(make_god.check(order))["views"].values())
    assert "human hands with five fingers" not in json.dumps(make_god.words(ORDER))
    for new, says in (({"back": "neck and shoulders covered by a smooth layer of golden fur"}, "only the head"), ({"look": head + ", bronze trousers"}, "trousers")):
        with pytest.raises(ValueError, match=says):
            make_god.check({**order, **new})
    assert make_god.check({**order, "look": head + ", bronze trousers", "legs": "trousers"})
    with pytest.raises(ValueError):
        make_god.check({**order, "legs": "socks"})


def test_an_animals_head_has_no_human_hair():
    head = {**ORDER, "look": "a tall god with a real ram's head, white wool, curled horns and long grey hair, a red cloak", "back": "white wool, a red cloak down to the heels"}
    with pytest.raises(ValueError, match="fur or feathers all over"):
        make_god.check(head)
    make_god.check({**head, "look": head["look"].replace(" and long grey hair", ", no human hair")})
    make_god.check({**head, "look": "a tall god with long grey hair, a white fur hat on the head, a red cloak"})


def test_only_what_is_wrong_is_painted_again(tmp_path, monkeypatch):
    """An order that keeps an earlier run's pictures: the faults are named, mended apart from each other, judged again, and every other pixel stays."""
    monkeypatch.syspath_prepend(str(D.PIPELINE))
    import numpy as np
    from PIL import Image, ImageDraw
    head = "Testa, a goddess, the whole head is that of a real lioness with golden fur, fur ending at the top of the neck, warm brown skin, long white linen dress"
    order = {**ORDER, "look": head, "back": "golden fur on the back of the head, long white linen dress", "legs": "", "item_look": "a tall lyre of bronze with seven strings", "earlier_picture": "run-1", "wrong": "front shoulder 1 linen cape, back neck"}
    order.pop("legs")
    person = Image.new("RGB", (896, 1152), (185, 186, 190))
    d = ImageDraw.Draw(person)
    for box in ((388, 60, 508, 200), (420, 190, 476, 260), (330, 240, 566, 700), (380, 700, 440, 1100), (456, 700, 516, 1100)):
        d.rectangle(box, fill=(120, 80, 40))
    for way in (-1, 1):
        d.line((448 + way * 100, 270, 448 + way * 380, 560), fill=(120, 80, 40), width=50)
    kept = tmp_path / "made/run-1/steps/n1_pictures"
    kept.mkdir(parents=True)
    person.save(tmp_path / "p.png")
    with zipfile.ZipFile(kept / "pictures.zip", "w") as z:
        z.writestr("job.json", json.dumps({**order, "earlier_picture": "", "wrong": ""}))
        for name in ("front", "left", "back", f"items/{order['item']}"):
            z.write(tmp_path / "p.png", f"refs/{order['name']}/{name}.png")
    monkeypatch.setattr(make_god, "MADE", tmp_path / "made")
    asked, card = [], []

    def judged(questions):
        asked.append(questions)
        if len(asked) == 1:                              # the left hand from behind and the item are wrong
            return ["PALM" if "back_hand1" in str(p) else "YES" if "item" in str(p) else make_god.FAULTS[next(k for k, f in make_god.FAULTS.items() if (f[2] or "-")[:40] == q[:40])][3] for p, q in questions]
        return [("BACK." if "_1.png" in str(p) else "PALM") if "hand" in str(p) else "YES" for p, _ in questions]

    def on_card(job, root, stage):
        card.append(stage)
        for f in json.loads((root / "faults.json").read_text("utf8")):
            for n in range(make_god.TRIED):
                new = Image.open(root / f["picture"]).convert("RGB")
                x, y, w, h = f["paint"] or (0, 0, 9, 9)
                spot = (x + 100, y + 60, x + 150, y + 120) if "shoulder" in f["id"] else (x + 5, y + 5, x + 25, y + 25)
                ImageDraw.Draw(new).rectangle(spot, fill=(n, 0, 200))
                new.save(root / "work" / job["name"] / "tries" / f"{f['id']}_{n}.png")
    monkeypatch.setattr(make_god, "judged", judged)
    monkeypatch.setattr(make_god, "on_card", on_card)
    root = tmp_path / "job"
    root.mkdir()
    with pytest.raises(SystemExit, match="another metal: not mended in 6 tries"):
        make_god.pictures(make_god.check(order), root)
    faults = {f["id"]: f for f in json.loads((root / "faults.json").read_text("utf8"))}
    assert set(faults) == {"front_shoulder1", "back_hand1", "back_neck", "item"} and card == ["mend"] and "bronze" in faults["item"]["words"] and "The linen cape lies" in faults["front_shoulder1"]["words"]
    assert "short fur is brown. The head above stays brown" in faults["back_neck"]["words"]
    refs = root / "refs" / order["name"]
    changed = (np.asarray(Image.open(refs / "back.png")) != np.asarray(person)).any(2)
    x, y, w, h = faults["back_hand1"]["box"]
    assert changed[y:y + h, x:x + w].any()
    for a, b, c, d in (faults[k]["paint"] for k in ("back_hand1", "back_neck")):
        changed[b:b + d, a:a + c] = False
    assert not changed.any()
    assert np.asarray(Image.open(refs / "back.png"))[y + 9, x + 9, 0] == 1       # the second try was the first good one
    assert all((refs / n).read_bytes() == (tmp_path / "p.png").read_bytes() for n in ("left.png", f"items/{order['item']}.png"))
    assert faults["front_shoulder1"]["named"] and (refs / "front.png").read_bytes() != (tmp_path / "p.png").read_bytes()      # nobody but the one who looked saw it
    with pytest.raises(ValueError, match="wrong is not allowed"):
        make_god.check({**order, "wrong": "her nose"})
    with pytest.raises(ValueError, match="somebody else"):
        make_god.check({**order, "item_look": "a tall lyre of silver with seven strings"})


def test_an_engine_that_answers_late_is_asked_again(monkeypatch):
    """On a PC short of memory one answer took over a minute, and 26 finished pictures were thrown away (27 December)."""
    monkeypatch.syspath_prepend(str(D.PIPELINE))
    import generate_gods as gg
    done = {"7": {"status": {"status_str": "success"}, "outputs": {}}}
    answers = iter([{"prompt_id": "7"}, TimeoutError("timed out"), done, None])

    def http(*_, **__):
        if isinstance(a := next(answers), Exception):
            raise a
        return a
    monkeypatch.setattr(gg, "http", http)
    monkeypatch.setattr(gg.lane, "_check_commit", lambda log: None)
    monkeypatch.setattr(gg.time, "sleep", lambda s: None)
    assert gg.run({}) == []


def test_a_judge_that_does_not_start_is_tried_three_times(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(D.PIPELINE))
    import generate_gods as gg
    said, failed = [], []
    (tmp_path / "answer.txt").write_text("BACK\n")

    def start(model):
        failed.append(model)
        if len(failed) < 3:
            raise RuntimeError("did not confirm in time")
    monkeypatch.setattr(make_god, "busy", lambda ledger: [])
    monkeypatch.setattr(make_god, "warm", lambda model: None)
    monkeypatch.setattr(gg, "say", lambda *row: said.append(row))
    monkeypatch.setattr(gg.lane, "start", start)
    monkeypatch.setattr(gg.lane, "stop", lambda model: None)
    monkeypatch.setattr(gg.lane, "run", lambda model, ask: {"output": str(tmp_path / "answer.txt")})
    assert make_god.judged([("hand.png", "PALM or BACK?")]) == ["BACK"] and len(failed) == 3 and "restored" in said[-1][1]
    failed[:] = []
    monkeypatch.setattr(gg.lane, "start", lambda model: (failed.append(model), (_ for _ in ()).throw(RuntimeError("no")))[1])
    with pytest.raises(RuntimeError):
        make_god.judged([("hand.png", "PALM or BACK?")])
    assert len(failed) == 3 and said[-1][0] == "job-done"
