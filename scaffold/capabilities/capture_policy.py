"""Shared consent gate for reads of identified screen captures.

This recognizes a label provided by the person or client. It does not infer
a file's origin from pixels or treat picking a file as granting permission.
"""
import re

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_CAPTURE = re.compile(r"(?:screen[ _.-]*(?:shot|capture|grab)|window[ _.-]*capture)", re.I)


def screen_input(words, names, settings=None):
    data = settings if isinstance(settings, dict) else {}
    labels = (words, *names, data.get("source"), data.get("image"), data.get("question"))
    return any(isinstance(value, str) and _CAPTURE.search(value) for value in labels)


def require_capture(data, names=()):
    if screen_input("", names, data) and data.get("capture_consent") is not True:
        raise ValueError("Confirm permission to read this screen capture before continuing.")
