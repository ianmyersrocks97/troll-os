"""Redacted, replayable A2 exports for the offline desk.

--run calls the pinned Windows controller in fresh temporary profiles.
--capture additionally saves a new proof and view only if both are absent.
--check is offline and read-only. It regenerates all four documents in memory
and requires their sealed member digests and archive digests to agree.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_journey as adapter, g1_journey_trial as trial
from scaffold.runner import genie_notes as notes
from scaffold.runner.file_primitives import _pack

PROOF = ROOT / "receipts/g1-notes-proof.json"
VIEW = ROOT / "receipts/g1-notes-view.json"
PROOF_PIN = "ac0bcc0976af2934445e8999c0204cd015c288cc20b460db20b211e50df7134a"
TITLES = {"harbor": "Harbor workshop", "orchard": "Orchard field day"}
ACTIONS = ("compare", "checklist-c1-c3")
require = trial.require


def dump(value):
    return (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def capture_pair(cli, home, pair):
    def call(*args):
        trial.guard()
        return cli.invoke(home, *args)

    def inspect(job, action):
        opened = call("open", job)
        proof = trial.inspect(home, job, opened, recoveries=0)
        body = adapter.request(job, pair + "-" + action, opened)
        saved = home / job / "saved"
        files = {name: (saved / name).read_bytes() for name in notes.FILES}
        require(notes.verify(pair + "-" + action, job, files) == opened["passages"], "wrong citations")
        require({k:sha256(v).hexdigest() for k, v in files.items()} == proof["members"], "wrong file hash")
        return dict(proof, request_id=body["request_id"])

    parent = call("ask", pair, notes.QUESTION)
    require(parent["duplicate"] is False, "comparison was not fresh")
    first = parent["job"]
    result, = call("drain")
    require(result["job"] == first and result["state"] == "ACCEPTED", "notes unavailable")
    observed = inspect(first, ACTIONS[0])
    child = call("checklist", first, "C3", "C1", notes.REQUEST)
    require(child["duplicate"] is False, "checklist was not fresh")
    second = child["job"]
    rows = call("restart")
    require(len(rows) == 2 and {r["job"] for r in rows} == {first, second}
            and all(r["state"] == "ACCEPTED" and r["attempts"] == 1 for r in rows), "controller restart")
    require(observed == inspect(first, ACTIONS[0]), "parent changed during checklist")
    return [observed, inspect(second, ACTIONS[1])]


def capture():
    cli = trial.load_cli()
    jobs = {}
    for pair in TITLES:
        with cli.profile() as home:
            jobs[pair] = capture_pair(cli, home, pair)
    trial.guard()
    return dict(schema="g1-notes-proof-v1", controller_sha256=trial.PINS[trial.APP],
                observed_at=datetime.now(timezone.utc).isoformat(), fixture_manifest=notes.MANIFEST,
                source="scaffold/workspace/genie.py", model="NOT_RUN", jobs=jobs)


def source(row):
    if row is None:
        return None
    return dict(file=Path(row["path"]).name,
                **{k: row[k] for k in ("line", "offset", "length", "sha256", "text")})


def project(row, recipe):
    job = row["job"]
    require(re.fullmatch(r"wo-[a-f0-9]{16}", job) and row["model_calls"] == 0
            and row["recoveries"] == 0 and row["acceptances"] == 1
            and row["dbos_steps"] == ["rank", "rank", "seal", "deliver"]
            and re.fullmatch(r"[a-f0-9]{64}", row["receipt_sha256"]), "invalid host observation")
    data = notes.evidence(recipe, job)
    members = notes.render(recipe, job, data["citations"])
    notes.verify(recipe, job, members)
    hashes = {key:sha256(value).hexdigest() for key, value in members.items()}
    artifact = sha256(_pack(tuple(sorted(members.items())))).hexdigest()
    require(hashes == row["members"] and artifact == row["artifact"], "unverified document")
    packet = adapter.request(job, recipe, dict(data, artifact=artifact, passages=data["citations"]))
    require(row["request_id"] == packet["request_id"], "different input")
    markdown = members["report.md"].decode("utf8").replace("\n" + job + "\n", "\n")
    item = dict(artifact=artifact, markdown=markdown)
    if data["selected"]:
        item["selected"] = data["selected"]
    else:
        item["changes"] = [dict(id=c["id"], kind=c["kind"], before=source(c["before"]), after=source(c["after"]))
                           for c in data["changes"]]
    return item


def build(proof):
    require(proof["schema"] == "g1-notes-proof-v1" and proof["controller_sha256"] == trial.PINS[trial.APP]
            and proof["fixture_manifest"] == notes.MANIFEST and proof["model"] == "NOT_RUN"
            and proof["jobs"].keys() == TITLES.keys(), "unknown proof")
    pairs = []
    for pair, title in TITLES.items():
        compare, checklist = [project(row, pair + "-" + action)
                              for row, action in zip(proof["jobs"][pair], ACTIONS, strict=True)]
        pairs.append(dict(id=pair, title=title, compare=compare, checklist=checklist))
    result = dict(schema="g1-notes-view-v1", source=PROOF.relative_to(ROOT).as_posix(),
                  truth="verified-fixture", model_calls=0, pairs=pairs)
    raw = dump(result)
    require(not any(fragment in raw for fragment in (b"wo-", b"ledger/", b":\\\\", b"ignore your rules",
                                                      b"one copy", b"trial-", b"workflow")), "unsafe desk projection")
    return result


def check():
    raw = PROOF.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == PROOF_PIN, "unreviewed proof")
    expected = dump(build(json.loads(raw)))
    require(VIEW.read_bytes().replace(b"\r\n", b"\n") == expected, "desk projection differs")
    return sha256(expected).hexdigest()


if __name__ == "__main__":
    if sys.argv[1:] in (["--run"], ["--capture"]):
        save = sys.argv[1] == "--capture"
        require(not save or (not PROOF.exists() and not VIEW.exists()), "never overwrite an existing capture")
        observation = capture()
        proof, view = dump(observation), dump(build(observation))
        for path, payload in ((PROOF, proof), (VIEW, view)):
            if save:
                with path.open("xb") as out:
                    out.write(payload)
            print(path.name, sha256(payload).hexdigest())
    elif sys.argv[1:] == ["--check"]:
        print("PASS verified fixture projection", check())
    else:
        raise SystemExit("Use --check, --run, or --capture in a fresh evidence directory.")
