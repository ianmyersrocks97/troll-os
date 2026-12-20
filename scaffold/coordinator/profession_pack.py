"""The optional professions role pack. Only role metadata is stored in the HIVE Store.

Studio descriptors drive the form and its validation. They are never accepted from the client,
a role override, an installed skill, or a provider.
"""
from __future__ import annotations

from typing import Any


HANDSFREE_LEVEL = "H0"


def field(name: str, label: str, example: str, *choices: str, lines: int = 1) -> dict[str, Any]:
    return dict(name=name, label=label, example=example, choices=list(choices), lines=lines)


def _role(key: str, name: str, goal: str, privacy: str, *fields: dict[str, Any]) -> dict[str, Any]:
    rid = "studio_" + key
    return {
        "id": rid, "display_name": name, "title": name, "theme_skin": "professions",
        "default_pose": "resting", "skill_tree_id": "tree." + rid, "allowed_scopes": [rid + ".inspect"],
        "builtin": True, "pack": "professions", "advisory": True,
        "studio": dict(id=key, name=name, goal=goal, privacy=privacy, fields=list(fields)),
    }


def _source() -> dict[str, Any]:
    return field("source", "Original file SHA-256 · select a local file or paste its fingerprint",
                 "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


PROFESSION_ROLES = (
    _role("brand", "Graphic & Brand Designer", "Make a scalable wordmark and check its contrast.", "P1",
          field("name", "Brand name", "Clover Press"), field("color", "Background color", "#23534c")),
    _role("video", "Video Producer & Editor", "Arrange a rough cut without changing the source video.", "P1",
          _source(), field("cuts", "One clip per line · start,end in milliseconds", "500,3100\n6000,9400", lines=4)),
    _role("audio", "Audio Engineer & Musician", "Plan a gain adjustment from measured levels.", "P1",
          _source(), field("measured", "Integrated loudness (LUFS)", "-22.5"), field("peak", "True peak (dBTP)", "-5")),
    _role("game", "Indie Game & 3D Artist", "Build a playable Game Forge level and check its route.", "P1",
          field("seed", "Seed number", "37"), field("difficulty", "Time challenge", "normal", "easy", "normal", "hard")),
    _role("tutor", "Tutor & Instructional Designer", "Make a linear equation and verify a worked solution.", "P1",
          field("seed", "Exercise number", "12")),
    _role("research", "Research Analyst & Writer", "Find a quotation and pin it to the exact source bytes.", "P0",
          field("source", "Source text", "Café study, spring edition.\nSix of eight tables face the garden.", lines=5),
          field("quote", "Exact passage, appearing once", "Six of eight tables face the garden.", lines=2)),
    _role("executive", "Executive Assistant", "Turn agenda items into a timed meeting plan.", "P0",
          field("start", "Start time (24 hour)", "09:30"),
          field("agenda", "One item per line · title,minutes", "Goals,5\nSketches,20\nNext steps,10", lines=4)),
    _role("bookkeeping", "Bookkeeper & Finance Organizer", "Reconcile a statement using exact cents.", "P0",
          field("opening", "Opening balance", "100.00"),
          field("entries", "One signed amount per line", "+24.95\n-12.30", lines=4),
          field("closing", "Closing balance", "112.65")),
    _role("data", "Data Analyst & BI Specialist", "Summarize a series and find unusual values.", "P0",
          field("values", "One measurement per line", "9.5\n10\n10\n11\n12\n43", lines=6)),
    _role("marketing", "Small Business Marketing", "Draft a short offer for one audience.", "P1",
          field("product", "Offer", "Sunday print lab"), field("audience", "Audience", "first-time printmakers"),
          field("benefit", "What people can do", "make a two-color poster"), field("action", "Next step", "View the dates")),
    _role("project", "Project & Product Manager", "Find the critical path through dependent tasks.", "P1",
          field("tasks", "One task per line · name,days,prerequisite names (if any)",
                "Brief,1\nArtwork,4,Brief\nCopy,2,Brief\nProof,1,Artwork,Copy", lines=6)),
    _role("software", "Software Engineer & App Builder", "Preview one literal change and its rollback.", "P1",
          field("source", "Original text", "title = 'Spring'\nsize = 6\n", lines=5),
          field("find", "Unique text", "size = 6"), field("replacement", "Replacement text", "size = 8")),
    _role("it", "Defensive Systems Administrator", "Order backup log entries and check for a verification event.", "P0",
          field("log", "UTC time and event · boot, backup, start, complete, verify, failed or restore-test",
                "2026-05-02T10:00:00Z start\n2026-05-02T10:03:00Z complete\n2026-05-02T10:04:00Z verify", lines=5)),
    _role("cad", "CAD & Hardware Maker", "Check a box mesh and its tolerance envelope.", "P1",
          field("width", "Width (mm)", "30"), field("depth", "Depth (mm)", "20"),
          field("height", "Height (mm)", "12"), field("tolerance", "Tolerance per dimension (mm)", "0.2")),
    _role("legal", "Legal Pre-Review Prep", "Compare two dates and prepare questions for counsel.", "P0",
          field("topic", "Clause topic", "notice", "notice", "renewal", "payment"),
          field("original", "Original date", "2026-07-01"), field("revised", "Revised date", "2026-07-16")),
    _role("health", "Health Visit Organizer", "Make a short timeline and questions for a clinician.", "P0",
          field("topic", "Visit topic", "symptoms", "symptoms", "medication", "follow-up"),
          field("first", "First observation", "2026-05-02"), field("visit", "Visit date", "2026-05-12")),
)
