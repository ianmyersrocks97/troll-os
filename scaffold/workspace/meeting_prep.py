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


class GeneralProject:
    """Generalized A2 meeting-prep workspace over arbitrary local files (zero PAIRS lock).

    Delegates ingestion, comparison, interactive revision history, and 5-slide Marp/HTML
    deck rendering to scaffold.docs_pipeline while enforcing Charter 3A/3B/5A/5B/M2.
    """

    HANDSFREE_LEVEL = "H0"

    def __init__(self, db, permitted=None, *, workspace_root=None, chunk_bytes=1536):
        from scaffold.docs_pipeline.compare import ComparisonWorkspace

        self.db = db
        self.permitted = permitted if permitted is not None else (lambda _scope: True)
        self.workspace_root = workspace_root
        self.chunk_bytes = chunk_bytes
        self._workspace = ComparisonWorkspace(db)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS general_drafts (identity TEXT PRIMARY KEY, deck BLOB NOT NULL)"
        )
        self.db.commit()

    def _require_scope(self, scope):
        if not self.permitted(scope):
            raise PermissionError(f"scope denied: {scope}")

    def start(self, path_a, path_b, selected=None, *, title="Meeting Prep", ocr=True):
        """Ingest and compare two arbitrary local documents and initialize revision 1."""
        from scaffold.docs_pipeline.compare import compare_documents

        self._require_scope("project.read")
        self._require_scope("draft.write")
        comparison = compare_documents(
            path_a,
            path_b,
            workspace_root=self.workspace_root,
            chunk_bytes=self.chunk_bytes,
            ocr=ocr,
        )
        return self._workspace.init_from_comparison(comparison, selected, title=title)

    def select(self, rev, selected_ids):
        """Select a subset of comparison claims for checklist and deck generation."""
        self._require_scope("project.read")
        self._require_scope("draft.write")
        return self._workspace.select_claims(rev, selected_ids)

    def edit(self, rev, claim_id, *, deadline=None, fact=None, task=None, note=None):
        """Apply a user date correction, fact correction, or manual checklist edit."""
        self._require_scope("project.read")
        self._require_scope("draft.write")
        provided = sum(x is not None for x in (deadline, fact, task))
        require(provided == 1, "exactly one of deadline, fact, or task is required")
        if deadline is not None:
            return self._workspace.correct_date(rev, claim_id, deadline, note=note)
        if fact is not None:
            return self._workspace.correct_fact(rev, claim_id, fact, note=note)
        return self._workspace.edit_checklist(rev, claim_id, task)

    def refresh(self, rev, path_a, path_b, *, ocr=True):
        """Re-ingest updated source documents and flag conflicts on manually edited tasks."""
        self._require_scope("project.read")
        self._require_scope("draft.write")
        return self._workspace.refresh_sources(
            rev,
            path_a,
            path_b,
            workspace_root=self.workspace_root,
            chunk_bytes=self.chunk_bytes,
            ocr=ocr,
        )

    def undo(self, rev):
        """Undo the latest revision, preserving full append-only revision history."""
        self._require_scope("project.read")
        self._require_scope("draft.write")
        return self._workspace.undo(rev)

    def compose(self):
        """Build and cache the deterministic 5-slide Marp Markdown + offline HTML deck."""
        from scaffold.docs_pipeline.deck import build_deck

        self._require_scope("project.read")
        self._require_scope("draft.write")
        if not self.permitted("renderer.available"):
            raise RuntimeError("renderer offline")
        _rev, state = self._workspace.current_state()
        identity = digest(state)
        existing = self.db.execute(
            "SELECT deck FROM general_drafts WHERE identity = ?", (identity,)
        ).fetchone()
        if existing is not None:
            return json.loads(existing[0])
        deck = build_deck(state)
        with self.db:
            self.db.execute(
                "INSERT INTO general_drafts(identity, deck) VALUES(?, ?) ON CONFLICT DO NOTHING",
                (identity, encode(deck)),
            )
        return deck

    def open(self):
        """Return the current workspace views (sources, checklist, slidePreview) or unavailable."""
        try:
            self._require_scope("project.read")
            rev, state = self._workspace.current_state()
            identity = digest(state)
            row = self.db.execute(
                "SELECT deck FROM general_drafts WHERE identity = ?", (identity,)
            ).fetchone()
            slide_preview = json.loads(row[0]) if row else None
            views = {
                "sources": [
                    {
                        "id": it["id"],
                        "kind": it["kind"],
                        "fact": it["fact"],
                        "quote": it["quote"],
                        "user_corrected": it["user_corrected"],
                        "citations": it["citations"],
                    }
                    for it in state["items"]
                ],
                "checklist": [
                    {
                        "id": it["id"],
                        "task": it["task"],
                        "manual": it["manual"],
                        "conflict": it["conflict"],
                        "citations": it["citations"],
                    }
                    for it in state["items"]
                ],
                "slidePreview": slide_preview,
            }
            return {
                "revision": rev,
                "title": state["title"],
                "doc_a": state["doc_a"],
                "doc_b": state["doc_b"],
                "claims": state["claims"],
                "selected_ids": state["selected_ids"],
                "views": views,
                "history": self._workspace.history(),
            }
        except PermissionError:
            return {"unavailable": True}

