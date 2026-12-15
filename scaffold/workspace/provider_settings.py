"""Read-only cloud review for the isolated W15 Pilot. No provider or transport."""
from dataclasses import dataclass
from enum import Enum
from time import monotonic

from hive import decision_gateway as gateway
from textual.containers import Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from scaffold.workspace import pantheon_desk as desk

ROUTE = "w18-unregistered-sample"
RECORDS = (
    ("Owner decision", "decisions/OWNER_2026-12-12.md",
     "43b52da1807bd761f32a681b2b009d03f4aa85f2bc2b2f2a816a92007cf935cd"),
    ("D16", "decisions/D16.md",
     "77ce4c2118d3c945b4f3ae31b6f1bfef9624c8f488f485290e84c8232447c201"),
    ("LiteLLM", "scaffold/config/litellm.config.yaml",
     "5d5c24e5fec0395af696ce75e212bf461fd6f35c7667d296fa7d9509e9a64583"),
)
DENIED = "Denied   /   HIVE blocked the unregistered route."
STALE = "Review expired or withdrawn. Reopen from Settings."
FAULT = "Denied   /   Could not verify the HIVE refusal."


class Offer(Enum):
    UNKNOWN = "Price unknown. No approved rate."
    FREE = "Advertised free. Price unverified. Still needs a key."


@dataclass(frozen=True, slots=True)
class Review:
    """Display choice only. No endpoint, content, pricing or grant can be supplied."""
    offer: Offer


def record_gate():
    # The exact raw records bind the owner answer and the three loopback entries.
    # No YAML interpolation, environment lookup or credential discovery.
    for label, relative, expected in RECORDS:
        try:
            if desk.sha(desk.read(desk.site.BASE / relative)) == expected:
                continue
        except Exception:
            pass
        return f"Denied   /   {label} record missing or changed."
    return None


def _context(host):
    host.ready()
    if host.ticket:
        host.inspect()
    elif host.name:
        desk.references(host.name)
    return desk.digest([host.name, host.planned, host.ticket])


def _decide(host, query):
    # Same private, versioned W15 policy and pinned W04 library. No model call.
    policy = gateway.ContextPolicy(policy_path=host.root / "policy.yaml", store_root=host.state)
    return gateway.DecisionGateway(policy).decide(query)


class ReviewSession:
    """One local eligibility check, consumed even on faults. D16 has no enable path."""

    def __init__(self, host, offer):
        self.host = host
        self.pending = None
        self.notice = record_gate()
        if not self.notice and type(offer) is Offer:
            self.context = _context(host)
            self.deadline = monotonic() + 60
            self.pending = Review(offer)
            self.notice = "Review only   /   Y checks local rules."
        elif not self.notice:
            self.notice = "Denied   /   Unsupported offer."

    def withdraw(self):
        self.pending = None

    def check(self, request: Review):
        issued = self.pending
        self.withdraw()
        if type(request) is not Review or request is not issued or type(request.offer) is not Offer:
            return STALE
        try:
            gate = record_gate()
            if gate:
                return gate
            if self.context != _context(self.host) or monotonic() >= self.deadline:
                return STALE
            kind = gateway.DecisionKind.MODEL_ROUTE
            query = gateway.DecisionRequest(kind, dict(task_id="w18-local-review",
                                                      candidates=[ROUTE], requested_tokens=0))
            expected = query.sha256()
            answer = _decide(self.host, query)
            gate = record_gate()
            if gate:
                return gate
            if self.context != _context(self.host) or monotonic() >= self.deadline:
                return STALE
            if (type(answer) is gateway.Decision and answer.kind is kind
                    and type(answer.policy_version) is int and answer.policy_version == 1
                    and type(answer.inputs_sha256) is str and answer.inputs_sha256 == expected == query.sha256()
                    and type(answer.outcome) is str and answer.outcome == "BLOCKED"
                    and answer.reasons == (f"{ROUTE}: not in policy",) and answer.evidence == ()):
                return DENIED
        except Exception:
            pass
        return FAULT


class CloudReview(ModalScreen):
    """Keep local job shortcuts out of review, particularly C (cancel)."""
    CSS = """
    CloudReview { background: #101d2b; padding: 0 2; color: #f3f8ff; }
    CloudReview #off { color: #80e5d8; text-style: bold; height: 2; }
    CloudReview #notice { color: #ffdf90; text-style: bold; height: 2; }
    CloudReview #terms { height: 12; }
    """
    labels = {"y": "Y Check", "x": "X Disable", "c": "C Cancel", "l": "L Back"}

    def __init__(self, host, offer):
        super().__init__()
        self.review = ReviewSession(host, offer)
        self.offer = offer

    def compose(self):
        yield Static("CLOUD OFF   /   Nothing sent   /   No job submitted", id="off", markup=False)
        yield Static("\n".join((
            self.offer.value,
            "D16 limits paid use to $0. Only the owner can add",
            "a key. Even free API keys are disabled here.",
            "A provider could receive prompts and project files.",
            "Data scope, terms and retention are unconfirmed.",
            "They need review and permission before any use.",
            "",
            "C or Esc cancels this review. X keeps cloud off.",
            "L returns without running work. A different task",
            "is available there: check a sample site locally.",
            "No AI. No upload. Q closes the demo.",
        )), id="terms", markup=False)
        yield Static(self.review.notice, id="notice", markup=False)
        with Horizontal():
            for key, label in self.labels.items():
                button = Button(label, id="review-" + key)
                button.styles.min_width = len(label) + 4
                yield button
        yield Static("Tab to move   Enter to choose", markup=False)

    def on_mount(self):
        self.query_one("#review-y").focus()

    def on_unmount(self):
        self.review.withdraw()

    def on_descendant_focus(self, event):
        event.stop()
        for button in self.query(Button):
            button.label = ("> " if button is event.widget else "") + self.labels[button.id[-1]]

    def on_button_pressed(self, event):
        event.stop()
        self.choose(event.button.id[-1])

    def on_key(self, event):
        if event.key in (*self.labels, "escape", "q"):
            event.stop()
            self.choose(event.key)

    def choose(self, key):
        if key == "y":
            notice = self.review.check(self.review.pending)
        else:
            self.review.withdraw()
            if key == "q":
                self.app.exit()
                return
            if key == "l":
                self.dismiss()
                return
            notice = "Disabled. Review cleared." if key == "x" else "Review cancelled. Cloud stays off."
        self.query_one("#notice", Static).update(notice)
        self.query_one("#review-y", Button).disabled = True
        self.query_one("#review-l").focus()


class ProviderDesk(desk.Preview):
    def show(self, page, progress, body, hint):
        if page == "Settings":
            body += "\nV   Review unknown cost   /   F   Review free claim"
        super().show(page + "   /   Cloud off", progress, body, hint)

    def on_key(self, event):
        if event.key in ("v", "f") and self.page.startswith("Settings") and not isinstance(self.screen, CloudReview):
            event.stop()
            event.prevent_default()
            offer = Offer.FREE if event.key == "f" else Offer.UNKNOWN
            try:
                self.push_screen(CloudReview(self.host, offer), self.return_local)
            except Exception:
                self.show("Check failed", "No trusted result", "Review unavailable. Nothing sent.", "Q closes.")

    def return_local(self, _):
        self.choose("t" if self.host.ticket else "m")
