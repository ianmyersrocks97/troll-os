"""Shared data for offline design commands. Importable without loading the execution runtime."""

class ActionError(ValueError):
    """Safe explanation that can be shown to the owner."""


class RequestHint(ActionError):
    """A fixed next step the native planner can display without preparing a job."""


class ActionBlocked(ActionError):
    """The job cannot run until a required resource or permission is available."""


COLORS = {
    "red": "#C81D25", "crimson": "#AC153D", "blue": "#2040C8", "gold": "#FFBE38",
    "yellow": "#F7CD42", "purple": "#8540C8", "black": "#252133", "white": "#FFF7EC",
    "pink": "#EE5896", "orange": "#EC611A", "violet": "#8247C3", "green": "#238454",
    "lavender": "#B499EA", "coral": "#FD786C", "teal": "#008C92",
}
