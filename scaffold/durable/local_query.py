"""Local-only DBOS adapter for disposable SQLite reporting jobs. No live queue or CLI smoke."""
import hashlib
import json
import os
import re
import sqlite3
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "evals/hive_sql")]
import sqlcheck

GATEWAY = "http://127.0.0.1:4000/v1"
MODEL = "openai/openai/gpt-oss-20b"
DEPLOYMENT = "0ac236a004961bfd92ec98d9bcf39e2ba829ca85e8126185b6ca2f68622851ee"
SCORER = "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac"
REPORTS = {"total": ("sum", sum), "highest": ("maximum", max), "lowest": ("minimum", min)}
ROWS = ((13, 2, 19, 7), (37, 1, 23, 4, 2))
STATE = ROOT / "evidence/hx-next"
MAX_OUTPUT = 512


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def packet(report):
    title, _ = REPORTS[report]
    return (f"SQLite schema: CREATE TABLE bins(qty INTEGER NOT NULL). Return the {title} of "
            "all qty values in bins. One aggregate, one row, one number. Use only the table.")


def safe_work(wid):
    if not re.fullmatch(r"HX-LAB-[a-z0-9-]{1,48}", wid):
        raise ValueError("invalid sandbox id")
    path = STATE / "runs" / wid
    if path.resolve() != path or STATE.resolve() != STATE:
        raise PermissionError("linked sandbox")
    return path


def data(path, rows):
    # DBOS intake can be replayed. Validate any existing dataset rather than appending.
    with sqlite3.connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='bins'").fetchone():
            db.execute("CREATE TABLE bins(qty INTEGER NOT NULL)")
            db.executemany("INSERT INTO bins VALUES(?)", [(n,) for n in rows])
        if tuple(x[0] for x in db.execute("SELECT qty FROM bins ORDER BY rowid")) != rows:
            raise ValueError("dataset changed")
    db.close()


def qrows(path):
    return tuple(r[0] for r in sqlcheck.run_readonly(path, "SELECT qty FROM bins ORDER BY rowid"))


def review(path, report, receipt):
    """Run the verifier-owned Inspect scorer again, including an unseen second input."""
    if digest(sqlcheck.__file__) != SCORER:
        raise PermissionError("untrusted scorer")
    route, verdict = receipt["routes_used"][0], receipt["verdict"]
    expected = hashlib.sha256((packet(report) + "\0" + digest(path / "0.db")).encode()).hexdigest()
    if (receipt["input_digest"] != expected or receipt["status"] != "PASS" or
            receipt["work_id"] != path.name or receipt["dbos_workflow_id"] != path.name or
            route["run_id"] != path.name or route["kind"] != "gateway" or
            route["model"] != "incumbent" or route["url"] != GATEWAY or
            route["served_by"] != MODEL or route["served_by_deployment"] != DEPLOYMENT or
            route["served_by_api_base"].rstrip("/") != "http://127.0.0.1:1234/v1" or
            route["finish_reason"] != "stop" or receipt["usage"]["paid_usd"] != 0 or
            verdict["passed"] is not True):
        raise ValueError("unbound receipt")
    sql = verdict["sql"]
    if not re.fullmatch(r"\s*select\s+(?:SUM|MAX|MIN)\s*\(\s*qty\s*\)(?:\s+as\s+\w+)?\s+from\s+bins\s*;?\s*", sql, re.I):
        raise ValueError("outside aggregate report grammar")
    for i, rows in enumerate(ROWS):
        db = path / f"{i}.db"
        if not db.is_file() or db.resolve() != db:
            raise ValueError("dataset missing or linked")
        if qrows(db) != rows:
            raise ValueError("dataset drift")
        if not sqlcheck.check(db, sql, [[REPORTS[report][1](rows)]], False, False).passed:
            raise ValueError("report mismatch")
    return {"scorer": SCORER, "datasets": [digest(path / f"{i}.db") for i in range(2)],
            "result": digest(path / "receipts" / (path.name + ".json")), "sql": sql}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise PermissionError("redirect denied")


def local_request(req, timeout):
    if req.full_url != GATEWAY + "/chat/completions" or json.loads(req.data)["model"] != "incumbent":
        raise PermissionError("unauthorized route")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    check = urllib.request.Request(GATEWAY + "/model/info",
                                   headers={"Authorization": req.get_header("Authorization")})
    with opener.open(check, timeout=5) as resp:
        rows = [m for m in json.load(resp)["data"] if m["model_name"] == "incumbent"]
    if (len(rows) != 1 or rows[0]["model_info"]["id"] != DEPLOYMENT or
            rows[0]["litellm_params"]["model"] != MODEL or
            rows[0]["litellm_params"]["api_base"] != "http://127.0.0.1:1234/v1"):
        raise PermissionError("gateway configuration drift")
    return opener.open(req, timeout=90)


def main(wid, report):
    path = safe_work(wid)
    if Path.cwd() != path or report not in REPORTS:
        raise PermissionError("wrong sandbox")
    for key in list(os.environ):
        if key.startswith(("DBOS_", "HIVE_")):
            del os.environ[key]
    os.environ.update(HIVE_STATE_DIR=str(path), HIVE_MODEL="incumbent", HIVE_GATEWAY_URL=GATEWAY,
                      HIVE_RUN_ID=wid, HIVE_MAX_TOKENS=str(MAX_OUTPUT), HIVE_REASONING_EFFORT="low")
    sys.path.insert(0, str(HERE.parent / "gateway"))
    import hive_wincred
    import hive_pipeline as hp
    from dbos import DBOS, SetWorkflowID

    @DBOS.step()
    def dispatch(job, route):
        if route["model"] != "incumbent" or route["url"] != GATEWAY:
            raise PermissionError("unapproved model")
        key = hive_wincred.read("hexGenieOS/litellm/2026-12-12")
        if not key:
            raise PermissionError("missing gateway credential")
        os.environ["HIVE_LANE_KEY"] = key
        try:
            return hp.execute_once(job, route, open_request=local_request)
        finally:
            os.environ.pop("HIVE_LANE_KEY", None)

    @DBOS.workflow()
    def run(wid, report):
        job = hp.intake(wid, packet(report), str(path / "0.db"))
        out = dispatch(job, hp.route(job))
        verdict = hp.verify(job, out, [[REPORTS[report][1](ROWS[0])]])
        return hp.store_receipt(job, out, verdict)

    for i, rows in enumerate(ROWS):
        data(path / f"{i}.db", rows)
    DBOS.launch()
    with SetWorkflowID(wid):
        DBOS.start_workflow(run, wid, report).get_result()
    DBOS.destroy()


if __name__ == "__main__":
    main(*sys.argv[1:])
