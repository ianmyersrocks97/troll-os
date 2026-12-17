"""Builder8 trial. No CLI fields, external files or user-provided request bodies."""
from pathlib import Path
import secrets
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import guest_env as env

MEMBERS = {"report.md", "report.html", "receipt.json", "evidence.json"}


def record(packet, phase, recipe, prior):
    c.need(set(packet) == {"phase", "recipe", "result", "budget", "yaml"} and phase in c.PHASES
           and packet["phase"] == phase and packet["recipe"] == c.recipe(recipe)
           and packet["yaml"] == "6.0.3", "phase-reply")
    ram = packet["budget"]
    if phase == "reopen":
        c.need(ram is None, "unexpected-budget")
    else:
        c.need(type(ram) is dict and set(ram) == {"ram_bytes", "disk_bytes", "cpu_busy", "cpu_total"},
               "missing-headroom")
        c.budget(ram["ram_bytes"], ram["disk_bytes"], ram["cpu_busy"], ram["cpu_total"])
    result = packet["result"]
    c.need(type(result) is dict and set(result) == {"job", "intent", "hashes", "members", "database"}
           and set(result["members"]) == MEMBERS and type(result["hashes"]) is list and len(result["hashes"]) == 4,
           "publication-reply")
    c.start(dict(job=result["job"], intent=result["intent"], version=c.PAYLOAD))
    for value in result["hashes"]:
        c.digest(value)
    pair = result["database"]
    c.need(type(pair) is list and len(pair) == 2 and all(type(n) is int and n >= 0 for n in pair), "identity")
    inodes = {tuple(pair)}
    for fields in result["members"].values():
        c.need(type(fields) is list and len(fields) == 4 and all(type(n) is int and n >= 0 for n in fields[1:])
               and fields[1] == pair[0], "member-identity")
        c.digest(fields[0])
        inodes.add(tuple(fields[1:3]))
    c.need(len(inodes) == 5 and ((prior is None and phase == "interrupt")
                                 or (phase != "interrupt" and prior == result)), "publication-replaced")
    return result


def trial(recipe):
    trial_root = Path("/tmp") / ("hx-notes13-" + secrets.token_hex(8))
    home = trial_root / "work"
    c.stop(home)
    trial_root.mkdir(mode=0o700)
    home.mkdir(mode=0o700)
    env.private(trial_root)
    env.private(home)
    prior, seal, budgets = None, env.state_seal(home), []
    for phase in c.PHASES:
        c.stop(home)
        c.need(env.state_seal(home) == seal, "between-phase-modification")
        child = env.spawn("hive_phase.py", home)
        try:
            c.send(child.stdin, dict(phase=phase, recipe=recipe, prior=prior, seal=seal))
            child.stdin.close()
            packet = c.read(child.stdout)
            c.need(child.stdout.read(1) == b"" and child.wait(timeout=6) == 0, "hive-exit")
        finally:
            env.finish(child)
        prior = record(packet, phase, recipe, prior)
        seal = env.state_seal(home)
        if packet["budget"] is not None:
            budgets.append(packet["budget"])
    return dict(recipe=recipe, job=prior["job"], intent=prior["intent"], artifact=prior["hashes"][3],
                members={key: fields[0] for key, fields in prior["members"].items()},
                verdicts=prior["hashes"][:2], seal=prior["hashes"][2], budgets=budgets,
                dbos_attempts=2, dbos_steps=4, hive_acceptances=1, reopened=True, publication_unchanged=True)


def main():
    release = env.bootstrap("guest_test.py", child=False)
    env.material()
    outcomes = [trial(name) for name in c.RECIPES]
    for key in ("job", "intent", "artifact"):
        c.need(len({item[key] for item in outcomes}) == 2, "recipe-collision")
    c.send(sys.stdout.buffer, dict(schema="hexgenie-linux-notes13-v1", status="PASS", payload=c.PAYLOAD,
                                 inventory=c.INVENTORY, code=release, application=c.version(release),
                                 hive_yaml="6.0.3", dbos_yaml="6.0.4", dbos="3.7.0", accounting="fixture",
                                 model_calls=0, paid_usd=0, results=outcomes))


if __name__ == "__main__":
    main()
