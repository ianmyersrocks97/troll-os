"""Private draft selection, persistent withdrawal and hash-addressed source revisions."""
from datetime import date
from pathlib import Path
import re
import sqlite3
import stat

from scaffold.runner import genie_notes as notes
from scaffold.runner.genie_documents import read, require, sha
from scaffold.workspace.meeting_prep import Project, manifest

CHOICES = (("C1", "C3"), ("C1", "C2"), ("C2", "C3"))


def connect(home, name):
    path = home / name
    require(path.resolve() == path and not path.is_symlink(), "indirect storage")
    for suffix in ("", "-journal", "-wal", "-shm"):
        item = Path(str(path) + suffix)
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and not info.st_file_attributes & 1024, "unsafe draft storage")
    return sqlite3.connect(path, timeout=0.25)


class Library:
    """The UI may select a closed pair, never supply a path or extend its permission."""
    def __init__(self, host):
        self.host = host
        self.host.check_stop()
        self.home = host.home
        self.index = connect(self.home, "meeting-index.sqlite")
        self.index.executescript("""
            CREATE TABLE IF NOT EXISTS selected (
                slot INTEGER PRIMARY KEY, pair TEXT NOT NULL, choice INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS withdrawn (pair TEXT PRIMARY KEY);
            INSERT OR IGNORE INTO selected VALUES (1, 'harbor', 0);
        """)

    def selected(self):
        pair, choice = self.index.execute("SELECT pair,choice FROM selected WHERE slot=1").fetchone()
        require(pair in notes.PAIRS and choice in range(len(CHOICES)), "invalid draft selection")
        return pair, choice

    def allowed(self, pair, scope):
        try:
            self.host.check_stop()
            return (pair in notes.PAIRS and scope in ("project.read", "draft.write", "renderer.available")
                    and not self.index.execute("SELECT 1 FROM withdrawn WHERE pair=?", (pair,)).fetchone())
        except Exception:
            return False

    def withdraw(self, pair):
        self.host.check_stop()
        require(pair in notes.PAIRS, "unapproved pair")
        with self.index:
            self.index.execute("INSERT OR IGNORE INTO withdrawn VALUES (?)", (pair,))

    def load(self, pair, choice):
        require(pair in notes.PAIRS and type(choice) is int and choice in range(len(CHOICES)),
                "unsupported draft")
        if not self.allowed(pair, "project.read"):
            raise PermissionError("source withdrawn")
        # Preserve the original Harbor C1/C3 desktop database and its saved manifest.
        name = "meeting.sqlite" if (pair, choice) == ("harbor", 0) else f"meeting-{pair}-{choice}.sqlite"
        db = connect(self.home, name)
        try:
            draft = Draft(db, lambda source, scope: pair == source and self.allowed(source, scope))
            if not db.execute("SELECT 1 FROM history").fetchone():
                draft.start(pair, CHOICES[choice], manifest())
            _, state, _ = draft._load()
            require(tuple(i["id"] for i in state["items"]) == CHOICES[choice], "draft selection changed")
            with self.index:
                if not self.allowed(pair, "project.read"):
                    raise PermissionError("source withdrawn")
                self.index.execute("UPDATE selected SET pair=?,choice=? WHERE slot=1", (pair, choice))
            return draft
        except Exception:
            db.close()
            raise


class Draft(Project):
    """Source bytes are immutable per hash. The active revision lives in the undo snapshot."""
    def __init__(self, db, permitted):
        super().__init__(db, permitted)
        db.execute("CREATE TABLE IF NOT EXISTS working_sources (pin TEXT PRIMARY KEY, body BLOB NOT NULL)")

    def _working(self, state):
        row = self.db.execute("SELECT body FROM working_sources WHERE pin=?", (state["working"],)).fetchone()
        require(row and sha(row[0]) == state["working"], "damaged source revision")
        return row[0]

    def _head(self, write=False):
        rev, state = super()._head(write)
        if "working" in state:
            self._working(state)
        return rev, state

    def revise(self, rev, key, value):
        """Edit only the dated v2 line. Equal-width ISO dates leave all other byte offsets intact."""
        with self.db:
            current, state = self._head(True)
            require(current == rev, "stale revision")
            item = next((i for i in state["items"] if i["id"] == key), None)
            require(item and key == "C1" and item["kind"] == "Changed", "choose the changed deadline")
            date_text = date.fromisoformat(value).isoformat()
            require(value == date_text, "use YYYY-MM-DD")
            (old_path, old_pin), (path, pin) = notes.SOURCES[state["pair"] + "-compare"]
            if "working" in state:
                raw = self._working(state)
                pin = state["working"]
            else:
                raw = read(notes.ROOT / path)
                require(sha(raw) == pin, "changed original")
            previous = read(notes.ROOT / old_path)
            require(sha(previous) == old_pin, "changed original")
            before, after = item["sources"]
            def fragment(citation, expected, body):
                actual, offset, size = citation.split(":")
                start, length = int(offset), int(size)
                require(actual == expected and 0 <= start < start+length <= len(body), "invalid citation")
                return start, body[start:start+length].decode("utf-8")
            _, old = fragment(before, old_pin, previous)
            start, quote = fragment(after, pin, raw)
            require(quote == item["quote"], "citation no longer matches")
            updated, count = re.subn(r"\b\d{4}-\d{2}-\d{2}\b", date_text, quote)
            require(count == 1 and updated not in (old, quote), "choose a distinct changed date")
            end = start + len(quote.encode())
            changed = raw[:start] + updated.encode() + raw[end:]
            require(len(changed) == len(raw), "source length changed")
            new_pin = sha(changed)
            self.db.execute("INSERT OR IGNORE INTO working_sources VALUES (?,?)", (new_pin, changed))
            state["working"] = new_pin
            require(self._working(state) == changed, "invalid stored bytes")
            for row in state["items"]:
                row["sources"] = [new_pin + cite[64:] if cite.startswith(pin + ":") else cite
                                  for cite in row["sources"]]
            item.update(fact=updated, quote=updated, conflict=item["manual"])
            if not item["manual"]:
                item.update(task=item["kind"] + " - " + updated)
            return self._append(rev, state)
