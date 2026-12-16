"""Local diagnostic composition over closed W28 pairs. No model, export, or arbitrary files."""
from datetime import date
from html import escape
import json
from pathlib import Path
import re

from scaffold.runner import genie_notes as notes
from scaffold.runner.genie_documents import digest, encode, read, require, sha

# The registry admits only these data flows, in topological order.
STEPS = (
    ("facts", "notes.compare", ["approvedNotes"]),
    ("chosen", "claims.select", ["facts", "selectedClaimIds"]),
    ("list", "tasks.derive", ["chosen"]),
    ("deck", "deck.compose", ["chosen", "list"]),
)
VIEWS = {"sources": "chosen", "checklist": "list", "slidePreview": "deck"}
SCOPES = ["project.read", "draft.write"]


def manifest(layout=("sources", "checklist", "slidePreview")):
    # The projection is versioned independently from the evidence in the project.
    implementation = digest([sha(read(Path(p))) for p in (__file__, notes.__file__)])
    return dict(schema="hive.app/1", id="meeting-prep", version=1,
                inputs=["approvedNotes", "selectedClaimIds"],
                steps=[dict(id=node, use=use, major=1, verifiedDigest=implementation, **{"from": edges.copy()})
                       for node, use, edges in STEPS[:4 if "slidePreview" in layout else 3]],
                views=[dict(component=name, bindsTo=VIEWS[name]) for name in layout],
                requestedScopes=SCOPES.copy())


def validate(app):
    layout = [view["component"] for view in app["views"]]
    require(0 < len(layout) == len(set(layout)) and set(layout) <= VIEWS.keys(), "unsupported layout")
    require(encode(app) == encode(manifest(layout)), "unknown graph or changed implementation")


def render(items):
    pages = ["Meeting prep - synthetic notes"]
    for item in items:
        correction = "" if item["quote"] == item["fact"] else "\nOriginal: " + item["quote"]
        pages += [item["id"] + " - " + item["fact"] + correction + "\n" + "\n".join(item["sources"]),
                  item["task"] + ("\nConflict - review manual edit" if item["conflict"] else "")]
    markdown = "\n\n---\n\n".join("# " + page for page in pages)
    return dict(markdown=markdown, html=render_markdown(markdown))


def render_markdown(markdown):
    """Only slide separators and first-level headings are markup. Escape every other byte."""
    pages = markdown.split("\n\n---\n\n")
    require(len(pages) == 5 and all(p.startswith("# ") for p in pages), "invalid deck")
    html = ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;">'
            '<title>Meeting prep</title><body>' +
            "".join("<section><h1>" + escape(lines[0]) + "</h1><pre>" +
                    escape("\n".join(lines[1:])) + "</pre></section>"
                    for page in pages if (lines := page[2:].splitlines())) + "</body></html>")
    return html


class Project:
    """Use one private SQLite connection per profile. Policy is supplied live by the host."""

    def __init__(self, db, permitted):
        self.db, self.permitted = db, permitted
        db.executescript("""
            CREATE TABLE IF NOT EXISTS layout (slot INTEGER PRIMARY KEY, app BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS history (rev INTEGER PRIMARY KEY, snapshot BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS drafts (identity TEXT PRIMARY KEY, deck BLOB NOT NULL);
        """)

    def _check(self, pair, write=False):
        require(pair in notes.PAIRS, "unapproved pair")
        for scope in SCOPES if write else SCOPES[:1]:
            if not self.permitted(pair, scope):
                raise PermissionError("source unavailable")

    def _head(self, write=False):
        row = self.db.execute("SELECT rev, snapshot FROM history ORDER BY rev DESC LIMIT 1").fetchone()
        require(row, "no project")
        state = json.loads(row[1])
        self._check(state["pair"], write)
        return row[0], state

    def _append(self, rev, state):
        self._check(state["pair"], True)
        result = self.db.execute("INSERT INTO history SELECT ?, ? WHERE "
                                 "(SELECT coalesce(max(rev),0) FROM history)=?",
                                 (rev+1, encode(state), rev))
        require(result.rowcount == 1, "stale revision")
        return rev+1

    def start(self, pair, selected, app):
        validate(app)
        self._check(pair, True)
        require(not self.db.execute("SELECT 1 FROM history").fetchone(), "project exists")
        changes, _ = notes.extract(pair + "-compare")
        facts = {c["id"]: c for c in changes}
        require(len(selected) == len(set(selected)) == 2 and set(selected) <= facts.keys(), "select two claims")
        items = []
        for key in selected:
            change = facts[key]
            row = change["after"] or change["before"]
            quote = row["text"]
            items.append(dict(id=key, quote=quote, fact=quote, task=change["kind"]+" - "+quote,
                              kind=change["kind"], manual=False, conflict=False,
                              sources=[f"{c['sha256']}:{c['offset']}:{c['length']}"
                                       for c in notes.citations([change])]))
        with self.db:
            rev = self._append(0, dict(pair=pair, items=items))
            self.db.execute("INSERT INTO layout VALUES(1,?)", (encode(app),))
        return rev

    def save_layout(self, app, *, expected):
        validate(app)
        with self.db:
            self._head(True)
            changed = self.db.execute("UPDATE layout SET app=? WHERE slot=1 AND app=?",
                                      (encode(app), encode(expected)))
            require(changed.rowcount == 1, "stale layout")

    def edit(self, rev, key, *, deadline=None, task=None):
        with self.db:
            current, state = self._head(True)
            require(current == rev, "stale revision")
            require((deadline is None) != (task is None), "one edit required")
            item = next((i for i in state["items"] if i["id"] == key), None)
            require(item, "unselected claim")
            if deadline is not None:
                # A correction is an overlay. The frozen source and its citation stay intact.
                replacement = date.fromisoformat(deadline).isoformat()
                updated, count = re.subn(r"\b\d{4}-\d{2}-\d{2}\b", replacement, item["quote"])
                require(count == 1 and item["fact"] != updated, "expected a changed date")
                item.update(fact=updated, conflict=item["manual"])
                if not item["manual"]:
                    item.update(task=item["kind"]+" - "+updated)
            else:
                require(isinstance(task, str) and task.isprintable() and 0 < len(task.strip())
                        and len(task) <= 240, "invalid task")
                item.update(task=task, manual=True, conflict=False)
            return self._append(rev, state)

    def undo(self, rev):
        with self.db:
            current, state = self._head(True)
            require(current == rev and rev > 1, "invalid undo")
            prior = json.loads(self.db.execute("SELECT snapshot FROM history WHERE rev=?", (rev-1,)).fetchone()[0])
            require(prior["pair"] == state["pair"], "wrong project")
            return self._append(rev, prior)

    def _load(self):
        rev, state = self._head()
        app = json.loads(self.db.execute("SELECT app FROM layout WHERE slot=1").fetchone()[0])
        validate(app)
        return rev, state, app

    def compose(self):
        with self.db:
            rev, state, app = self._load()
            require(len(app["steps"]) == 4, "no deck requested")
            self._check(state["pair"], True)
            identity = digest([state, app["steps"]])
            if self.db.execute("SELECT 1 FROM drafts WHERE identity=?", (identity,)).fetchone():
                return False
            if not self.permitted(state["pair"], "renderer.available"):
                raise RuntimeError("renderer offline")
            deck = render(state["items"])
            self.db.execute("BEGIN IMMEDIATE")
            require((rev, state, app) == self._load(), "stale render")
            self._check(state["pair"], True)
            if not self.permitted(state["pair"], "renderer.available"):
                raise RuntimeError("renderer offline")
            return self.db.execute("INSERT INTO drafts VALUES(?,?) ON CONFLICT DO NOTHING",
                                   (identity, encode(deck))).rowcount == 1

    def open(self):
        try:
            rev, state, app = self._load()
            views = {}
            for view in app["views"]:
                name = view["component"]
                if name == "slidePreview":
                    row = self.db.execute("SELECT deck FROM drafts WHERE identity=?",
                                          (digest([state, app["steps"]]),)).fetchone()
                    views[name] = json.loads(row[0]) if row else None
                else:
                    keys = ("fact", "quote") if name == "sources" else ("task", "conflict")
                    views[name] = [{k: item[k] for k in ("id", "sources", *keys)} for item in state["items"]]
            self._check(state["pair"])
            return dict(revision=rev, app=app, views=views)
        except PermissionError:
            return {"unavailable": True}
