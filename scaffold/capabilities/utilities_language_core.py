"""Shared, file-free validation for bounded utility requests."""
from __future__ import annotations

from datetime import datetime
import re

from .office_language import _LABEL, _Q, _Request, _Unrecognized, _check, _match
from .platform_language import _LOCAL
from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
ID = _LABEL
Q = rf"({_Q})"
STAMP = r"\d{4}-\d{2}-\d{2}T\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)"
HASH = r"[0-9a-f]{64}"
CONSENT = re.compile(r"^(?:i consent(?: to local processing)?|with my consent)\s*[,;:.!-]\s*",re.I)
OWNED = re.compile(r"^i own this file\s*[,;:.!-]\s*",re.I)


def check(ok, reason="Check the values and limits for this request."):
    _check(ok,reason)


def fixed(words, pattern, help_text):
    found = _match(pattern,words)
    check(found,help_text)
    return found


def rows(text, maximum=64, minimum=1):
    values = [v.strip() for v in text.split(";")]
    check(minimum<=len(values)<=maximum and all(values),
          f"Use {minimum} to {maximum} entries separated by semicolons.")
    return values


def parts(text, maximum=64, minimum=1):
    values = re.split(r",\s*(?:and\s+)?|\s+and\s+",text,flags=re.I)
    check(minimum<=len(values)<=maximum and all(values),
          f"Use {minimum} to {maximum} values separated by commas or ‘and’.")
    return values


def labels(text, maximum=64):
    values = parts(text,maximum)
    check(all(_match(ID,x) and x.isascii() for x in values) and len(values)==len({v.lower() for v in values}),
          "Use distinct short labels, with no paths or spaces.")
    return values


def stamp(raw):
    try:
        result = datetime.fromisoformat(raw.upper())
    except ValueError:
        raise ActionError("Give a valid timestamp including its UTC offset.") from None
    check(result.tzinfo is not None,"Include the UTC offset in each timestamp.")
    return result


def unique(records, field="id"):
    check(len(records)==len({r[field].casefold() for r in records}),"Choose distinct labels for each entry.")
    return records


class Request(_Request):
    """Quoted data, attachment names and postscript text can never supply permission."""

    def __init__(self,text,names):
        if type(text) is not str or len(text)>4096:
            raise _Unrecognized
        text = re.sub(r"^(?:hey )?(?:trollie|troll os|tee|genie|hexgenie)[\s,.!:\-]+","",text.strip(),flags=re.I)
        self.authorized = bool(_LOCAL.match(text))
        self.consent = bool(CONSENT.match(text))
        self.owner = bool(OWNED.match(text))
        for pattern in (_LOCAL,CONSENT,OWNED):
            if pattern.match(text):
                text = pattern.sub("",text,count=1)
                break
        super().__init__(text,names)
        if re.search(r"\b(?:stop|undo|revoke|refuse|disallow|instead|also|hive[- ]*\d+)\b",self.words,re.I):
            raise _Unrecognized

    def literal(self,ref,limit=512):
        answer = self.value(ref,limit)
        check(not re.search(r"[\x00-\x1f\x7f]",answer),"Use short, single-line values in quotes.")
        return answer

    def require_permission(self):
        check(self.authorized,"Confirm authorization for this local operation before processing the supplied data.")
        return True

    def require_consent(self):
        check(self.consent,"Include a separate consent statement for local processing of the selected recording or capture.")
        return True

    def selected(self, extensions, low=1, high=1):
        check(low<=len(self.names)<=high and all(name.lower().endswith(tuple(extensions)) for name in self.names),
              "Select only the required local files, in the stated order.")
        return self.names[:]
