"""Read-only job projection for a trusted, scope-bound T3 session. No agent launch."""
import hashlib
import re


def require(ok):
    if not ok:
        raise ValueError("unbound order, invalid cursor or incomplete history")


def fields(record):
    # Never forward source names, notes, paths, credentials, tool commands or raw diff text.
    state = record["state"]
    require(type(state) is str and re.fullmatch("[A-Z_]{1,32}", state))
    shown = dict(state=state)
    spec = record["spec"]
    for name in ("width", "height"):
        if name in spec:
            require(type(spec[name]) is int and 1 <= spec[name] <= 4096)
            shown[name] = spec[name]
    if "format" in spec:
        require(spec["format"] in ("PNG", "JPEG"))
        shown["format"] = spec["format"]
    if "committed" in record:
        require(type(record["committed"]) is bool)
        shown["committed"] = record["committed"]
    return shown


def bind(store, session, permitted_job, active):
    """Host resolves one existing job and live read permission before exposing review()."""
    require(type(session) is str and re.fullmatch("[a-f0-9]{32}", session))
    notes = re.fullmatch("wo-[a-f0-9]{16}", permitted_job)
    require(notes or re.fullmatch("[a-f0-9]{32}", permitted_job))
    event_job = ("delivery/" if notes else "") + permitted_job
    key = ("genie/" if notes else "forge/") + permitted_job
    thread = hashlib.sha256(f"{session}/{event_job}".encode()).hexdigest()

    def review(cursor=0):
        require(active() is True and type(cursor) is int and cursor >= 0)
        latest = store.project_job(event_job)
        rec = latest["record"]
        require(rec and rec.get("job") == permitted_job and not latest["gaps"]
                and rec == store.get(key) and cursor <= latest["event_cursor"])
        old = {}
        if cursor:
            previous = store.project_job(event_job, through_seq=cursor)
            require(previous["event_cursor"] == cursor and not previous["gaps"])
            old = fields(previous["record"])
        new = fields(rec)
        diff = {k: [old.get(k), new.get(k)] for k in sorted(old.keys() | new.keys())
                if old.get(k) != new.get(k)}
        require(active() is True)
        return dict(thread=thread, job=permitted_job, cursor=latest["event_cursor"],
                    view=new, diff=diff, approval="required", actions=[])

    return review
