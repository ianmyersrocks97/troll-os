"""Closed English forms for private office jobs.

This layer can name an operation and its settings. It has no file access and
cannot run an engine, select examples, or authorize permissions. Ambiguity
leaves the job unplanned. Only the caller's file picker supplies source names.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import PureWindowsPath
import re
import unicodedata

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# Quote before matching verbs and separators. Preserve the exact case, punctuation
# and whitespace of user text, even when it contains words that look like actions.
_Q = r"\ue000[0-9]{1,3}\ue001"
_QUOTES = re.compile(r'"([^"]*)"|“([^”]*)”|(?<!\w)\'([^\'\n]*)\'(?!\w)|‘([^’]*)’')
_NAME = re.compile(r"[\w\- ()@+,.'\[\]]{1,114}")
_LABEL = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_DEC = r"-?[0-9]{1,10}(?:\.[0-9]{1,8})?"
_MONEY = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,10})(?:\.[0-9]{1,2})?"
_RATE = r"[0-9]{1,3}(?:\.[0-9]{1,2})?"
_DO = r"(?:make|create|generate|build|prepare|write|draft)(?: me)?(?: an?| the| my)?"
_CALC = r"(?:(?:calculate|compute|estimate|work out|show|find|give me|what is|what's)(?: me)? (?:the )?)?"
_CHANGE = r"(?:convert|turn|export|save|change|transform)"
_TEXT = (".txt", ".md")
_SHEET = (".csv", ".json", ".xlsx")
# Restrict unquoted free-form fields. Literal quoted fields never trigger actions.
_CHAIN = re.compile(
    r"\b(?:and then|then|do not|don['’]t|cancel|never|instead|except|without|"
    r"upload|download|send|publish|post|share|submit|sign|install|execute|overwrite|"
    r"delete|erase|remove|start|launch|shell|powershell|cmd|grant|authorize|(?<!gross )pay|wire)\b|"
    r"\b(?:and|also|plus)\s+(?:run|open|print|email|make|create|move|convert|export|save|edit|encrypt|copy|rename)\b|"
    r"[<>|&\x60\\]|\$\(|://", re.I)

_KINDS = {
    ".txt": "text|plain text|text file|txt|txt file",
    ".md": "markdown|markdown document|markdown file|md|md file",
    ".pdf": "pdf|pdf file|pdf document|scan|scanned pdf|pdf form",
    ".docx": "word document|word file|docx|docx file|word",
    ".xlsx": "excel|excel file|excel workbook|xlsx|xlsx file|workbook|spreadsheet|excel spreadsheet",
    ".csv": "csv|csv file|spreadsheet", ".json": "json|json file",
    ".zip": "zip|zip file|archive|zip archive",
    ".png": ("png|png file|image|picture|photo|screenshot|screen shot|screen-shot|"
             "screencapture|screen capture|screen-capture|screen grab|screen-grab|screengrab"),
    ".py": "python file|python module|module",
    ".vtt": "captions|webvtt|vtt|vtt file|caption file", ".eml": "email|message|eml|eml file",
    ".jpg": "jpg|image|picture|photo", ".jpeg": "jpeg|image|picture|photo",
}


class _Unrecognized(Exception):
    """An unsupported form. Let other closed parsers try the complete request."""


def _check(ok, message=None):
    if not ok:
        if message:
            raise ActionError(message)
        raise _Unrecognized


def _match(pattern, value):
    return re.fullmatch(pattern, value, re.I)


def _bounded(value, low, high):
    result = int(value)
    _check(low <= result <= high)
    return result


def _day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ActionError("Give a valid calendar date in YYYY-MM-DD format.") from None


def _fixed(value):
    return int(Decimal(value.replace(",", "")) * 100)


def _number(value):
    return float(value) if "." in value else int(value)


def _series(value, minimum=2, maximum=500):
    bits = re.split(r"\s*,\s*(?:and )?| and | +", value.strip())
    _check(minimum <= len(bits) <= maximum and all(_match(_DEC, bit) and abs(_number(bit)) <= 1e9 for bit in bits))
    return [_number(bit) for bit in bits]


def _basename(value):
    return (type(value) is str and _NAME.fullmatch(value) and not value.startswith((".", " "))
            and not value.endswith((".", " ")) and not PureWindowsPath(value).is_reserved()
            and len(value.encode("utf-8")) <= 220)


def _ext(name):
    return PureWindowsPath(name).suffix.casefold()


def _normalize(value):
    return unicodedata.normalize("NFC", value).casefold()


class _Request:
    def __init__(self, text, names):
        _check(type(text) is str and 1 <= len(text) <= 4096
               and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ue000\ue001]", text))
        _check(type(names) is list and len(names) <= 16 and all(_basename(n) for n in names))
        self.files = {_normalize(n): n for n in names}
        _check(len(self.files) == len(names))
        self.names = names[:]
        self.quoted = {}

        def protect(m):
            _check(len(self.quoted) < 150)
            token = "\ue000" + str(len(self.quoted)) + "\ue001"
            self.quoted[token] = next(v for v in m.groups() if v is not None)
            return token

        words = _QUOTES.sub(protect, text.strip())
        _check(not re.search(r'["“”]', words))
        _check(not _CHAIN.search(words))
        words = re.sub(r"^(?:please[, ]+)?(?:(?:can|could|will|would) you (?:please )?)?", "", words, flags=re.I)
        words = re.sub(r"(?:,? please)?[?.!]*$", "", words, flags=re.I).strip()
        self.words = " ".join(words.split())

    def value(self, part, limit=512):
        part = part.strip()
        if part in self.quoted:
            literal = self.quoted[part]
        else:
            _check(not re.search(_Q, part) and _match(r"[\w][\w ,.'’?!#()+-]*", part))
            literal = part
        _check(bool(literal.strip()) and len(literal) <= limit)
        return literal

    def selection(self, ref, allowed, *, count=None, minimum=1):
        """Bind a whole selection or an exact permutation. Never take the first match."""
        _check(self.names and all(_ext(n) in allowed for n in self.names))
        ref = ref.strip()
        norm = _normalize(self.quoted.get(ref, ref))
        if norm in self.files:
            ordered = [self.files[norm]]
        else:
            parts = re.split(r",\s*(?:and )?| and | followed by | then ", ref, flags=re.I)
            if len(parts) > 1:
                ids = [_normalize(self.quoted.get(p.strip(), p.strip())) for p in parts]
                _check(all(k in self.files for k in ids) and len(set(ids)) == len(ids))
                ordered = [self.files[k] for k in ids]
            else:
                _check(ref not in self.quoted)
                name = ref.casefold()
                noun = re.sub(r"^(?:all (?:of )?)?(?:(?:the|my|this|these|those|both|our) )?(?:(?:selected|attached|provided|uploaded) )?", "", name)
                single = {"it", "this", "file", "attachment"}
                plural = {"these", "them", "files", "attachments", "selection", "selected files"}
                forms = set.intersection(*(set(_KINDS.get(_ext(n), "").split("|")) for n in self.names))
                forms.discard("")
                if all(_ext(n) in (*_TEXT, ".docx", ".pdf") for n in self.names):
                    forms.add("document")
                if all(_ext(n) in _TEXT for n in self.names):
                    forms.update(("note", "text document"))
                single.update(forms)
                plural.update(k + "s" for k in forms)
                _check(noun in single | plural)
                if noun in single:
                    _check(len(self.names) == 1, "Choose just one matching file for this request.")
                if name.startswith("both "):
                    _check(len(self.names) == 2)
                ordered = self.names[:]
        _check(len(ordered) == len(self.names) and len(ordered) >= minimum and (count is None or count == len(ordered)),
               "Select only the files named in this request, in the order to use them.")
        return ordered

    def one(self, ref, *extensions):
        return self.selection(ref, extensions, count=1)[0]


def _pages(value):
    pages = []
    for token in re.split(r"\s*,\s*(?:and )?| and ", value):
        part = _match(r"([0-9]{1,2})(?:(?:\s*[-–]\s*| to | through )([0-9]{1,2}))?", token)
        _check(part)
        start, end = int(part[1]), int(part[2] or part[1])
        _check(1 <= start <= end <= 40, "Select ascending page ranges from 1 to 40.")
        pages.extend(range(start, end + 1))
    _check(0 < len(pages) <= 40, "Choose at most 40 PDF pages.")
    return pages


def _schema(text):
    schema = {}
    for item in re.split(r",\s*(?:and )?| and ", text):
        field = _match(rf"({_LABEL})(?:\s*:\s*| (?:as )?)(text|string|integer|int|bool|boolean)", item.strip())
        _check(field and field[1].casefold() not in {k.casefold() for k in schema} and len(schema) < 26,
               "Give each column once, in file order, with text, integer or Boolean as its type.")
        kind = field[2].casefold()
        schema[field[1]] = {"string": "text", "integer": "int", "boolean": "bool"}.get(kind, kind)
    return schema


def _convert(r):
    w = r.words
    if m := _match(rf"{_CHANGE} (.+?) (?:to|as|into) (?:an? )?(csv|json|xlsx|excel|excel workbook|excel spreadsheet|spreadsheet)(?: file)?(?: (?:with|using) (?:columns?|schema)[: ]+(.+))?", w):
        source = r.one(m[1], *_SHEET)
        fmt = m[2].lower()
        if fmt.startswith("excel") or fmt == "spreadsheet":
            fmt = "xlsx"
        _check(_ext(source) != "." + fmt)
        options = {"schema": _schema(m[3])} if m[3] else {"schema_mode": "preserve"}
        return 70, {"source": source, "format": fmt, **options}
    encoding = r"(ascii|utf[- ]?8|utf[- ]?16|latin[- ]?1)"
    if m := _match(rf"(?:transcode|re-?encode|convert) (.+?) from {encoding} (?:to|into) {encoding}", w):
        canonical = {"ascii": "ascii", "utf8": "utf-8", "utf16": "utf-16", "latin1": "latin-1"}
        original, new = [canonical[re.sub("[- ]", "", s.casefold())] for s in (m[2], m[3])]
        _check(original != new)
        return 12, {"kind": "text", "source": r.one(m[1], ".txt"), "from": original, "to": new}
    if m := _match(rf"{_CHANGE} (.+?) (?:to|as|into) (?:an? )?(?:offline )?html(?: file| document)?", w):
        return 49, {"source": r.one(m[1], ".md")}
    if m := _match(rf"{_DO} (?:text[- ]only )?(pdf(?: file)?|word(?: document)?|docx) "
                   rf"(?:from|of|using) (.+?)(?: (?:titled|called|named) ({_Q}))?", w):
        title = {"title": r.value(m[3], 52)} if m[3] else {}
        if m[1].lower().startswith("pdf"):
            return 43, {"format": "pdf", "source": r.one(m[2], *_TEXT, ".docx"), **title}
        return 42, {"template": "document", "source": r.one(m[2], *_TEXT, ".pdf"), **title}
    if m := _match(rf"{_CHANGE} (.+?) (?:to|as|into) (?:an? )?(?:text[- ]only )?(docx|word(?: document)?|pdf|plain text|txt|text)(?: file)?(?: (?:titled|called|named) ({_Q}))?(?: (?:as )?text only)?", w):
        kind = m[2].lower()
        title = {"title": r.value(m[3], 52)} if m[3] else {}
        if kind == "pdf":
            return 43, {"format": "pdf", "source": r.one(m[1], *_TEXT, ".docx"), **title}
        if kind in ("text", "plain text", "txt"):
            _check(not title)
            return 43, {"format": "txt", "source": r.one(m[1], ".pdf")}
        return 42, {"template": "document", "source": r.one(m[1], ".txt", ".md", ".pdf"), **title}
    if m := _match(rf"{_DO} (?:pdf (?:print )?proof|print (?:preview|proof)) (?:from|of|for) (.+?) (?:titled|named|called) ({_Q})", w):
        return 15, {"source": r.one(m[1], ".txt"), "title": r.value(m[2], 52)}
    if m := _match(rf"{_DO} (?:reader|reading view|offline reader) (?:for|from) (.+?) (?:titled|called) ({_Q})", w):
        return 121, {"source": r.one(m[1], *_TEXT), "title": r.value(m[2], 120)}
    if m := _match(rf"{_DO} (?:large[- ]print|high[- ]contrast) (?:copy|version) of (.+?) at ([0-9]{{3}})% (?:with )?(#[a-f0-9]{{6}}|black|white)(?: text)? on (#[a-f0-9]{{6}}|black|white)", w):
        colors = {"black": "#000000", "white": "#FFFFFF"}
        return 131, {"source": r.one(m[1], *_TEXT), "zoom_percent": _bounded(m[2], 125, 400),
                     "foreground": colors.get(m[3].lower(), m[3]), "background": colors.get(m[4].lower(), m[4])}


def _documents(r):
    w = r.words
    if m := _match(r"(?:combine|join|merge|concatenate) (.+?)(?: (?:into|as) (?:one|a single|a) pdf)?", w):
        files = r.selection(m[1], (".pdf",), minimum=2)
        _check(len(files) <= 12, "Combine up to twelve PDFs at a time.")
        return 44, {"parts": [{"file": name, "pages": "all"} for name in files]}
    if m := _match(r"(?:extract|copy|keep|split out|select|pull out) (?:the )?pages? ([0-9 ,a-z–-]+?) (?:of|from|in) (.+?)(?: (?:into|as) (?:an? |one )?(?:new )?pdf)?", w):
        return 44, {"parts": [{"file": r.one(m[2], ".pdf"), "pages": _pages(m[1])}]}
    if m := _match(r"(?:extract|read|get|pull|copy) (?:all |the )?(?:plain )?text (?:from|in|of) (.+)", w):
        return 43, {"format": "txt", "source": r.one(m[1], ".pdf")}
    if m := _match(r"(?:read|show me|list (?:the )?pages (?:of|in)) (.+)", w):
        return 43, {"source": r.one(m[1], ".pdf")}
    if m := _match(r"(?:ocr|run ocr on|recognize text in) (.+)", w) or _match(r"make (.+) searchable", w):
        return 53, {"source": r.one(m[1], ".pdf")}
    if m := _match(rf"fill (?:in )?(?:the )?field ({_Q}|{_LABEL}) (?:of|on|in) (.+?) (?:with|as) ({_Q})", w):
        value = r.value(m[3], 120)
        _check(value.isascii())
        return 45, {"source": r.one(m[2], ".pdf"), "fields": {r.value(m[1], 80): value}}
    if m := _match(r"(?:reconcile|compare) (?:the |my )?(?:bank )?statements?(?: in| from)?[: ]+(.+)", w):
        first, second = r.selection(m[1], (".csv",), count=2)
        return 67, {"first": first, "second": second}
    if m := _match(r"(?:diff|compare|show (?:me )?(?:the )?differences? (?:in|between)) (.+)", w):
        first, second = r.selection(m[1], _TEXT, count=2)
        return 48, {"source": first, "revision_source": second}
    if m := _match(rf"(?:replace|change) ({_Q}) (?:with|to) ({_Q}) in (.+)", w):
        return 41, {"source": r.one(m[3], *_TEXT),
                    "edits": [{"before": r.value(m[1], 3000), "after": r.value(m[2], 3000)}]}
    if m := _match(r"(?:proofread|clean up (?:the )?spacing in|fix (?:the )?(?:spacing|repeated words) in) (.+)", w):
        return 55, {"source": r.one(m[1], *_TEXT)}
    if m := _match(r"(?:document|(?:generate|write|create|make) (?:the )?api (?:documentation|docs) for) (.+)", w):
        return 58, {"source": r.one(m[1], ".py")}
    if m := _match(r"(?:explain|audit|show|list|check) (?:me )?(?:the |all )?(?:excel |spreadsheet )?formulas? (?:in|for|from|on) (.+)", w):
        return 77, {"source": r.one(m[1], ".xlsx")}


def _file_ops(r):
    from .office_tools_files import _DATA, _SAFE
    w = r.words
    selected = {_ext(n) for n in r.names}
    if m := _match(r"(?:zip(?: up)?|compress|put|pack|bundle) (.+?)(?: (?:into|as|in) (?:an? |one |a single )?(?:zip(?: file| archive)?|archive))?", w):
        _check(not re.match(r"^(?:put|pack|bundle) ", w, re.I) or re.search(r"\b(?:zip|archive)\b", w, re.I))
        return 23, {"operation": "compress", "files": r.selection(m[1], _DATA)}
    if m := _match(rf"{_DO} (?:zip|zip archive|zip file|archive) (?:of|for|from|with|containing) (.+)", w):
        return 23, {"operation": "compress", "files": r.selection(m[1], _DATA)}
    if m := _match(r"(?:unzip|unpack|decompress|extract(?: (?:the |all )?(?:files|contents) (?:of|from))?) (.+)", w):
        return 23, {"operation": "extract", "archive": r.one(m[1], ".zip")}
    if m := _match(r"(?:find|show|identify|check for|list|look for) (?:the |any )?(?:exact |identical )?duplicates?(?: files?)?(?: (?:among|in|within|from|across) (.+))?", w):
        return 25, {"files": r.selection(m[1] or "selected files", selected, minimum=2)}
    if m := _match(r"(?:how (?:large|big) (?:is|are)|(?:measure|calculate|show|check|find) (?:me )?(?:the )?(?:combined |total )?(?:file size|size|disk usage|disk space) (?:of|for)) (.+)", w):
        return 26, {"files": r.selection(m[1], selected)}
    if m := _match(r"(?:show|list|get|inspect|catalog|index|check) (?:me )?(?:the )?(?:file )?(?:metadata|properties)(?: (?:for|of|on|from) (.+))?", w):
        return 35, {"files": r.selection(m[1] or "selected files", selected)}
    if m := _match(r"(?:hash|checksum) (.+?)(?: (?:with|using) (sha[- ]?256|sha[- ]?512|blake2b))?", w):
        return 24, {"source": r.one(m[1], *selected), "algorithm": re.sub("[- ]", "", (m[2] or "sha256").lower())}
    if m := _match(rf"{_CALC}(sha[- ]?256|sha[- ]?512|blake2b)(?: hash| checksum| digest)? (?:of|for|on) (.+)", w):
        return 24, {"source": r.one(m[2], *selected), "algorithm": re.sub("[- ]", "", m[1].lower())}
    if m := _match(rf"(?:save|make|create|rename) (?:a |an? renamed )?copy of (.+?) (?:called|named|as|to) ({_Q}|[\w.-]+)", w):
        name = r.one(m[1], *_SAFE)
        new = r.value(m[2], 114)
        _check(_basename(new) and _ext(new) == _ext(name) and _normalize(name) != _normalize(new),
               "Give the copy a new plain name with the original extension.")
        return 21, {"source": name, "destination": new}
    if m := _match(rf"(?:number|batch rename|make numbered copies of) (.+?) (?:with|using) (?:the )?prefix ({_Q}|{_LABEL})", w):
        prefix = r.value(m[2], 64)
        _check(_match(_LABEL, prefix))
        return 27, {"files": r.selection(m[1], _SAFE), "prefix": prefix}
    if m := _match(rf"(?:find|list|show|search for) (?:me )?(?:the )?(?:selected )?files? (?:with|containing|named|whose names contain) ({_Q}|[\w.-]+)(?: in (?:the |their )?(?:file ?)?names?)?", w):
        return 22, {"files": r.selection("selected files", selected), "query": r.value(m[1], 80), "exclude": []}
    if m := _match(rf"(?:back up|{_DO} (?:versioned )?backup of) (.+?)(?: as)? version ([0-9]{{1,6}}),? (?:and )?(?:keep|keeping) (?:the )?(?:last )?([0-9]{{1,4}})(?: versions?)?", w):
        return 30, {"files": r.selection(m[1], _DATA), "version": _bounded(m[2], 1, 999999),
                    "keep_last": _bounded(m[3], 1, 1000)}
    if m := _match(rf"(?:find|look for|search for) ({_Q}|[\w.-]+) (?:in|inside) (.+)", w):
        return 38, {"archive": r.one(m[2], ".zip"), "query": r.value(m[1], 80)}
    if m := _match(rf"search (?:inside )?(.+?) for ({_Q}|[\w.-]+)", w):
        return 38, {"archive": r.one(m[1], ".zip"), "query": r.value(m[2], 80)}


def _knowledge(r):
    if not all(_ext(n) in _TEXT for n in r.names):
        return None

    def corpus(ref):
        files = r.selection(ref, _TEXT)
        rows = [{"id": f"doc{i}", "file": name} for i, name in enumerate(files, 1)]
        return {"documents": rows, "selected_ids": [v["id"] for v in rows]}

    w = r.words
    m = _match(r"(?:search|rank) (.+?) for (?:the )?(?:(exact )?(?:word|term) )?(.+)", w)
    if m:
        ref, exact, query = m[1], m[2], m[3]
    elif m := _match(r"(?:find|look for|search for) (?:the )?(?:(exact )?(?:word|term) )?(.+?) (?:in|inside|across) (.+)", w):
        ref, exact, query = m[3], m[1], m[2]
    else:
        ref = None
    if ref:
        term = r.value(query, 180)
        data = corpus(ref)
        if re.fullmatch("[a-zA-Z0-9]{1,80}", term) and not w.lower().startswith("rank "):
            return 421, {**data, "term": term}
        _check(not exact, "For exact lookup, choose one word containing only English letters or digits.")
        return 422, {**data, "query": term, "limit": len(data["documents"])}
    if m := _match(r"(?:using|based on|according to|from|ask) (.+?)(?:[:,] |:)(.+)", w):
        query = r.value(m[2], 200)
        _check(_match(r"(?:who|what|which|where|when|why|how|whose)\b.+", query))
        return 428, {**corpus(m[1]), "question": query, "minimum_terms": 1}
    if m := _match(r"(?:extract|list|collect|pull) (?:the )?(?:fields|labels) (.+?) from (.+)", w):
        fields = [r.value(v, 80) for v in re.split(r",\s*(?:and )?| and ", m[1], flags=re.I)]
        _check(1 <= len(fields) <= 20 and len({_normalize(v) for v in fields}) == len(fields))
        return 429, {**corpus(m[2]), "fields": fields}


def _list_items(r, values, maximum=100):
    parts = re.split(r"\s*;\s*|\s*,\s*(?:and )?| and ", values, flags=re.I)
    _check(1 <= len(parts) <= maximum)
    return [r.value(p) for p in parts]


def _personal(r):
    w = r.words
    if m := _match(rf"(?:{_DO} )?(?:checklist|task list|to[- ]?do list)(?: (?:due|for) ({_DATE}))?(?::\s*| (?:of|with|for|containing|to) )(.+)", w):
        tasks = []
        due = _day(m[1]) if m[1] else None
        for i, part in enumerate(re.split(r"\s*;\s*|\s*,\s*(?:and )?| and ", m[2], flags=re.I), 1):
            _check(i <= 100)
            piece = _match(rf"(?:(\[x\]|\[ \]) )?(.+?)(?: due ({_DATE}))?", part)
            _check(piece and not (due and piece[3]))
            label = r.value(piece[2])
            _check(not re.search(r"\bdue\b", label, re.I) or piece[2] in r.quoted,
                   "Use a due date like 2027-01-31, or quote the whole task as plain text.")
            tasks.append({"id": f"task{i}", "task": label, "done": (piece[1] or "").lower() == "[x]",
                          "due": _day(piece[3]) if piece[3] else due})
        return 85, {"tasks": tasks}
    if m := _match(rf"{_DO} (?:calendar|ics)(?: event| entry| file)? (?:called |titled )?({_Q}) (?:on )?({_DATE}) (?:at )?([0-9]{{2}}:[0-9]{{2}}) ([A-Za-z_/]+) for ([0-9]{{1,4}}) (?:minutes?|mins?)(?: every ([0-9]{{1,3}}) days? for ([0-9]{{1,3}}) (?:times|occurrences))?", w):
        local = _day(m[2]) + "T" + m[3]
        _check(0 <= int(m[3][:2]) < 24 and 0 <= int(m[3][3:]) < 60)
        _check(m[4].upper() == "UTC" or re.fullmatch(r"[A-Za-z_]+/[A-Za-z_]+(?:/[A-Za-z_]+)?", m[4]))
        return 84, {"title": r.value(m[1], 100), "id": "event1", "local_start": local,
                    "zone": "UTC" if m[4].upper() == "UTC" else m[4], "minutes": _bounded(m[5], 1, 1440),
                    "every_days": _bounded(m[6] or "1", 1, 365), "count": _bounded(m[7] or "1", 1, 100)}
    if m := _match(rf"{_DO} (?:a )?([0-9]{{1,3}})[ -]minute (?:meeting )?agenda (?:for|called|titled) ({_Q})[: ]+(.+)", w):
        records = []
        for i, raw in enumerate(re.split(r"\s*[;,]\s*(?:and )?| and ", m[3], flags=re.I), 1):
            item = _match(r"(.+?) (?:for )?([0-9]{1,3}) (?:minutes?|mins?)", raw)
            _check(item and i <= 80)
            records.append({"id": f"item{i}", "subject": r.value(item[1], 180), "minutes": _bounded(item[2], 1, 480)})
        budget = _bounded(m[1], 1, 480)
        _check(sum(t["minutes"] for t in records) <= budget, "The agenda items exceed the stated meeting duration.")
        return 97, {"meeting": r.value(m[2]), "minutes": budget, "records": records}
    if m := _match(rf"(?:record|log|total|calculate) (?:my )?(?:time|hours) (?:for|on) ({_LABEL}) (?:on )?({_DATE}) from ([0-9]{{2}}:[0-9]{{2}}) to ([0-9]{{2}}:[0-9]{{2}}) utc", w):
        start, end = (_day(m[2]) + "T" + v + ":00Z" for v in (m[3], m[4]))
        try:
            _check(datetime.fromisoformat(start) < datetime.fromisoformat(end))
        except ValueError:
            raise ActionError("Use a 24-hour clock with an end time after the start.") from None
        return 88, {"sessions": [{"id": "session1", "project": m[1], "start": start, "end": end}]}
    if m := _match(rf"{_DO} (?:a )?note (?:called |titled )?({_Q}) in (?:the )?(?:notebook )?({_Q})[: ]+({_Q})", w):
        return 87, {"notebook": r.value(m[2]), "notes": [
            {"id": "note1", "title": r.value(m[1]), "text": r.value(m[3], 3000), "links": []}]}
    if m := _match(rf"(?:save|create|write|draft) (?:a |an? local )?(?:prompt|prompt template) (?:named |called )?({_LABEL})[: ]+({_Q})", w):
        return 425, {"kind": "prompt", "id": m[1], "text": r.value(m[2], 3500)}
    if m := _match(r"(?:find|search|look up|list|show me) (?:the )?(?:(?:installed|local|hive) )?(?:tools|capabilities|catalog|tool catalog) (?:for|about|matching|named|related to) (.+)", w):
        return 585, {"query": r.value(m[1], 100)}


def _writing(r):
    w = r.words
    if m := _match(rf"(?:replace|change) ({_Q}) (?:with|to) ({_Q}) in ({_Q})", w):
        return 41, {"text": r.value(m[3], 3500), "edits": [{"before": r.value(m[1]), "after": r.value(m[2])}]}
    if m := _match(rf"(?:diff|compare|show (?:the )?differences? between) ({_Q}) (?:with|to|and|against) ({_Q})", w):
        return 48, {"text": r.value(m[1], 3500), "revision": r.value(m[2], 3500)}
    if m := _match(rf"(?:proofread|fix the spacing in|clean up)(?: this(?: text)?)?[: ]+({_Q})", w):
        return 55, {"text": r.value(m[1], 3800)}
    if m := _match(rf"(?:convert|render|turn) (?:this )?markdown (?:to|into|as) html[: ]+({_Q})", w):
        return 49, {"markdown": r.value(m[1], 3800)}
    if m := _match(rf"{_DO} (pdf|word document|docx|word file)(?: (?:called|titled|named) ({_Q}))?(?:\s*:\s*| (?:saying|containing|with (?:the )?text|from) )({_Q})", w):
        args = {"text": r.value(m[3], 3800)}
        if m[2]:
            args["title"] = r.value(m[2], 52)
        if m[1].lower() == "pdf":
            _check(all(v.isascii() for v in args.values()), "Use DOCX to preserve non-ASCII characters in this document.")
            return 43, {**args, "format": "pdf"}
        return 42, {**args, "template": "document"}
    if m := _match(rf"{_DO} (?:a )?letter to ({_Q}) from ({_Q}) (?:about|saying) ({_Q}) (?:including|with) (.+)", w):
        return 54, {"audience": r.value(m[1]), "sender": r.value(m[2]), "purpose": r.value(m[3]),
                    "points": _list_items(r, m[4], 20)}
    if m := _match(rf"{_DO} (?:a )?(?:5|five)[ -]slide (?:deck|presentation) (?:called|titled) ({_Q})[: ]+(.+)", w):
        slides = []
        for item in re.split(r"\s*;\s*", m[2]):
            slide = _match(rf"({_Q})\s*:\s*({_Q})", item)
            _check(slide)
            slides.append({"heading": r.value(slide[1], 48), "body": [r.value(slide[2], 72)]})
        _check(len(slides) == 5, "Provide five headings and five matching slide texts.")
        return 46, {"title": r.value(m[1]), "slides": slides}
    if m := _match(rf"{_DO} (?:book proof|print layout) (?:called|titled) ({_Q})[: ]+(.+)", w):
        return 51, {"title": r.value(m[1], 50), "sections": _list_items(r, m[2], 15)}
    if m := _match(rf"{_DO} (?:quiz|study quiz) (?:about|on|for) ({_Q}) (?:from|using) ({_Q})", w):
        topic, notes = r.value(m[1], 100), r.value(m[2], 3600)
        _check(all(a.strip() and b.strip() for a, _, b in (line.partition(":") for line in notes.splitlines() if line.strip())))
        return 133, {"topic": topic, "notes": notes}
    if m := _match(rf"{_DO} flashcards (?:for|due) ({_DATE})[: ]+(.+)", w):
        cards = []
        for i, item in enumerate(re.split(r"\s*;\s*", m[2]), 1):
            pair = _match(rf"({_Q})\s*(?::|=)\s*({_Q})", item)
            _check(pair)
            cards.append({"id": f"card{i}", "front": r.value(pair[1], 300), "back": r.value(pair[2], 700)})
        return 122, {"today": _day(m[1]), "cards": cards}
    if m := _match(rf"(?:check|calculate|measure) (?:my )?typing (?:speed|accuracy) (?:for|against) ({_Q})(?:,? i typed| with) ({_Q}) in ({_DEC}) seconds?", w):
        _check(.01 <= _number(m[3]) <= 86400)
        return 123, {"reference": r.value(m[1], 1400), "typed": r.value(m[2], 1400), "seconds": _number(m[3])}


def _cash_rows(r, body):
    rows = []
    for clause in re.split(r"\s*;\s*|,\s+(?:and )?| and ", body, flags=re.I):
        m = _match(rf"({_Q}|[\w -]{{1,100}}?)\s*(?:=|:| )\s*\$({_MONEY})", clause)
        _check(m and len(rows) < 50)
        rows.append({"category": r.value(m[1], 100), "cents": _fixed(m[2])})
    return rows


def _inventory(raw):
    rows = []
    for clause in re.split(r"\s*[;,]\s*(?:and )?| and ", raw, flags=re.I):
        m = _match(rf"({_LABEL})\s*(?:=|:| )\s*([0-9]{{1,7}})", clause)
        _check(m and len(rows) < 100)
        rows.append({"sku": m[1], "quantity": _bounded(m[2], 0, 1_000_000)})
    return rows


def _financial(r):
    """Arithmetic on given amounts. A quote or invoice is always an unsent draft."""
    w = r.words
    if m := _match(r"(?:what (?:percentage|percent) is|calculate (?:the )?percentage(?: of)?) (-?[0-9]{1,12}) (?:of|out of|over) ([0-9]{1,12})", w):
        _check(int(m[2]) > 0, "Use a positive denominator for the percentage.")
        return 62, {"part": int(m[1]), "base": int(m[2])}
    if m := _match(r"(-?[0-9]{1,12}) is what (?:percent|percentage) of ([0-9]{1,12})", w):
        _check(int(m[2]) > 0)
        return 62, {"part": int(m[1]), "base": int(m[2])}
    if m := _match(rf"{_CALC}(?:monthly (?:loan )?payments?|loan repayments?|amortization(?: schedule)?|(?:a )?loan schedule) (?:on|for) (?:an? )?\$({_MONEY})(?: loan)? at ({_RATE})%(?: annual(?: interest| rate)?| apr)? (?:over|for) ([0-9]{{1,3}}) (months?|years?)", w):
        months = int(m[3]) * (12 if m[4].lower().startswith("year") else 1)
        _check(_fixed(m[1]) > 0 and 1 <= months <= 600 and _fixed(m[2]) <= 50000)
        return 65, {"principal_cents": _fixed(m[1]), "annual_bps": _fixed(m[2]), "months": months}
    if m := _match(rf"{_CALC}compound interest (?:on|for) \$({_MONEY}) at ({_RATE})%(?: annually| per year| annual interest| apr)?(?:,? compounded (annually|yearly|quarterly|monthly|weekly|daily))? (?:for|over) ([0-9]{{1,3}}) years?(?:,? compounded (annually|yearly|quarterly|monthly|weekly|daily))?", w):
        _check(bool(m[3]) != bool(m[5]), "Say how often to compound, such as monthly or annually.")
        periods = {"annually": 1, "yearly": 1, "quarterly": 4, "monthly": 12, "weekly": 52, "daily": 365}
        _check(_fixed(m[2]) <= 20000)
        return 66, {"principal_cents": _fixed(m[1]), "annual_bps": _fixed(m[2]),
                    "periods_per_year": periods[(m[3] or m[5]).lower()], "years": _bounded(m[4], 1, 100)}
    if m := _match(rf"(?:{_DO} )?(?:monthly )?budget (?:for )?([0-9]{{4}}-[0-9]{{2}})[: ]+income[: ]+(.+?)(?:,? |; )(?:expenses|costs)[: ]+(.+)", w):
        _day(m[1] + "-01")
        return 63, {"month": m[1], "income": _cash_rows(r, m[2]), "costs": _cash_rows(r, m[3])}
    if m := _match(rf"(?:{_DO} (?:spending |expense )?pivot chart|group (?:my )?(?:expenses|spending) by category)[: ]+(.+)", w):
        return 68, {"rows": _cash_rows(r, m[1])}
    if m := _match(rf"(?:record|log) (?:an? )?expense (?:of )?\$({_MONEY}) (?:at|from) ({_Q}) on ({_DATE}) (?:for|under) ({_Q})", w):
        return 64, {"transactions": [{"id": "expense1", "merchant": r.value(m[2], 128), "date": _day(m[3]),
                                      "category": r.value(m[4], 100), "cents": _fixed(m[1])}]}
    if m := _match(rf"{_DO} (?:draft )?(?:([a-z]{{3}}) )?(invoice|quote|quotation) (?:for|to) ({_Q})(?: in ([a-z]{{3}}))?[: ]+(.+?) (?:with|plus) ({_RATE})% (?:sales )?tax", w):
        _check(not (m[1] and m[4]))
        currency = (m[1] or m[4] or "").upper()
        _check(len(currency) == 3, "Specify a three-letter currency and the tax rate for this draft.")
        lines = []
        for part in re.split(r"\s*;\s*|,\s+(?:and )?| and ", m[5], flags=re.I):
            item = _match(rf"([0-9]{{1,6}}) (?:x )?({_Q}|[\w -]{{1,120}}?) (?:at|@|for) (\$?)({_MONEY})(?: each| per unit)?", part)
            _check(item and (not item[3] or currency == "USD") and len(lines) < 100)
            lines.append({"description": r.value(item[2], 120), "quantity": _bounded(item[1], 1, 100000),
                          "unit_cents": _fixed(item[4])})
        _check(_fixed(m[6]) <= 10000)
        return 72, {"kind": "Invoice" if m[2].lower() == "invoice" else "Quotation", "recipient": r.value(m[3], 100),
                    "currency": currency, "tax_bps": _fixed(m[6]), "items": lines}
    if m := _match(rf"(?:check|verify|compare) (?:my )?(?:inventory|stock)(?: counts?)?[: ]+expected[: ]+(.+?)(?:,? |; )(?:counted|actual)[: ]+(.+)", w):
        return 71, {"expected": _inventory(m[1]), "counted": _inventory(m[2])}
    if m := _match(r"clean (?:up )?(?:(?:the|my) )?inventory(?: (?:table|counts))?[: ]+(.+)", w):
        return 69, {"rows": _inventory(m[1])}
    if m := _match(rf"(?:adjust|update|track) (?:local |a copy of )?(?:inventory|stock) (?:for )?({_LABEL}) from ([0-9]{{1,7}}) by ([+-][0-9]{{1,7}})", w):
        qty = _bounded(m[2], 0, 1_000_000)
        _check(int(m[3]) and qty + int(m[3]) >= 0)
        return 483, {"stock": [{"sku": m[1], "quantity": qty}],
                     "movements": [{"id": "adjustment1", "sku": m[1], "delta": int(m[3])}]}
    if m := _match(rf"{_DO} (?:draft |local )?(?:product )?listing for ({_Q}) (?:with )?sku ({_LABEL}) (?:at|for) ([a-z]{{3}}) ({_MONEY}),? (?:quantity |stock )([0-9]{{1,7}})", w):
        return 484, {"products": [{"sku": m[2], "title": r.value(m[1], 160), "currency": m[3].upper(),
                                  "price_cents": _fixed(m[4]), "quantity": _bounded(m[5], 0, 1_000_000)}]}
    if m := _match(rf"{_CALC}gross pay for ({_LABEL}) (?:for|working) ([0-9]{{1,3}}) hours? at \$({_MONEY}) (?:per|an) hour(?:,| with)? overtime (?:after|over) ([0-9]{{1,3}}) hours? at ([1-5](?:\.[0-9]{{1,4}})?)x", w):
        rate = _fixed(m[3])
        factor = int(Decimal(m[5]) * 10000)
        _check(rate > 0 and factor <= 50000)
        return 487, {"regular_minutes": _bounded(m[4], 0, 744)*60, "overtime_bps": factor,
                     "time": [{"id": m[1], "minutes": _bounded(m[2], 0, 744)*60, "hourly_cents": rate}]}
    if m := _match(r"compare (?:the )?(?:unit prices|offers|prices) in ([a-z]{3})[: ]+(.+)", w):
        rows, units = [], set()
        for i, item in enumerate(re.split(r"\s*;\s*| (?:versus|vs\.?|and) ", m[2], flags=re.I), 1):
            part = _match(rf"({_Q})[: ]+([0-9]{{1,7}}) ?(kg|g|l|ml|each) (?:for|at) ({_MONEY})", item)
            _check(part and i <= 100)
            unit = part[3].lower()
            units.add({"kg": "g", "l": "ml"}.get(unit, unit))
            rows.append({"id": f"offer{i}", "source": r.value(part[1], 160), "currency": m[1].upper(),
                         "unit": unit, "quantity": _bounded(part[2], 1, 1_000_000), "total_cents": _fixed(part[4])})
        _check(len(rows) >= 2 and len(units) == 1)
        return 489, {"offers": rows}
    if m := _match(rf"(?:analyze|analyse|measure|summarize) campaign ({_LABEL}) (?:on|for) ({_DATE})[: ]+([0-9]{{1,10}}) impressions,? ([0-9]{{1,10}}) clicks,? ([0-9]{{1,10}}) conversions,? (?:and )?\$({_MONEY}) (?:spend|spent)", w):
        _check(int(m[3]) >= int(m[4]) >= int(m[5]))
        return 494, {"campaign": m[1], "daily": [{"date": _day(m[2]), "impressions": int(m[3]), "clicks": int(m[4]),
                                                  "conversions": int(m[5]), "spend_cents": _fixed(m[6])}]}


def _tables(r):
    w = r.words
    if m := _match(rf"{_DO} (?:spreadsheet|excel table|workbook) with (?:columns )?({_Q}|{_LABEL}) and ({_Q}|{_LABEL})[,;]? (?:sum|total) ({_Q}|{_LABEL})[: ]+(.+)", w):
        columns = [r.value(name, 64) for name in m.group(1, 2)]
        _check(columns[0] != columns[1] and r.value(m[3], 64) == columns[1])
        rows = []
        for clause in re.split(r"\s*;\s*|,\s+", m[4]):
            part = _match(rf"({_Q}|[\w .-]{{1,80}}?)\s*(?:=|:| )\s*(-?[0-9]{{1,11}})", clause)
            _check(part and len(rows) < 500)
            rows.append([r.value(part[1], 120), int(part[2])])
        return 61, {"columns": columns, "rows": rows, "sum_column": columns[1]}
    if m := _match(rf"{_CALC}(?:statistics|stats|mean|average|median|minimum|maximum|sum|sample standard deviation) (?:of|for) (-?[0-9].+)", w):
        return 147, {"values": _series(m[1])}
    if m := _match(rf"{_CALC}(?:summary|mean|average|median|range) of ({_Q})[: ]+(.+)", w):
        _check(len(w) <= 180)
        return 157, {"question": w.replace(m[1], r.value(m[1], 100)), "measure": r.value(m[1], 100), "values": _series(m[2])}
    if m := _match(rf"{_DO} (line chart|line graph|histogram)(?: (?:with|using) ([0-9]{{1,2}}) bins)? (?:called|titled) ({_Q}) (?:for|of|measuring) ({_Q})[: ]+(.+)", w):
        histogram = m[1].lower() == "histogram"
        _check(histogram == bool(m[2]))
        settings = {"bins": _bounded(m[2], 2, 32)} if histogram else {}
        values = _series(m[5])
        _check(min(values) < max(values))
        return 148, {"kind": "histogram" if histogram else "line", "title": r.value(m[3], 100),
                     "measure": r.value(m[4], 80), "values": values, **settings}
    if m := _match(rf"{_DO} (?:local )?dashboard (?:called|titled) ({_Q})[: ]+(.+)", w):
        rows = []
        for clause in re.split(r"\s*;\s*", m[2]):
            part = _match(rf"({_Q})[: ]+({_Q})[: ]+({_DEC})", clause)
            _check(part)
            rows.append({"group": r.value(part[1], 80), "label": r.value(part[2], 160), "value": _number(part[3])})
        return 149, {"title": r.value(m[1]), "rows": rows}
    if m := _match(r"(?:fit|run|compute|calculate) (?:a )?linear regression (?:for|with|on) x\s*[=:]?\s*([0-9, .-]+?)(?:;| and|,) y\s*[=:]?\s*([0-9, .-]+)", w):
        x, y = _series(m[1], 3), _series(m[2], 3)
        _check(len(x) == len(y) and len(set(x)) > 1 and len(set(y)) > 1)
        return 150, {"x": x, "y": y}


def _polynomial(expression, max_degree):
    """Only signed integer constants and powers of x. No expression evaluator."""
    _check(not re.search(r"[0-9]\s+[0-9]", expression))
    raw = expression.lower().replace(" ", "").replace("²", "^2").replace("³", "^3").replace("−", "-")
    _check(0 < len(raw) <= 160)
    terms = re.findall(r"[+-]?[^+-]+", raw)
    _check("".join(terms) == raw and len(terms) <= 32)
    coeff = [0] * (max_degree + 1)
    for term in terms:
        sign = -1 if term[0] == "-" else 1
        part = term.lstrip("+-")
        if re.fullmatch("[0-9]{1,5}", part):
            coeff[0] += sign * int(part)
        else:
            m = re.fullmatch(r"(?:([0-9]{1,5})\*?)?x(?:\^([0-9]{1,2}))?", part)
            _check(m)
            degree = _bounded(m[2] or "1", 0, max_degree)
            coeff[degree] += sign * int(m[1] or "1")
    _check(all(abs(c) <= 10_000 for c in coeff))
    while len(coeff) > 1 and not coeff[-1]:
        coeff.pop()
    return coeff


def _numeric(r):
    w = r.words
    if m := _match(rf"(?:{_DO}|pick|choose|give me) ([0-9]{{1,3}}) random (?:numbers?|integers?) (?:from|between) (-?[0-9]{{1,10}}) (?:and|to) (-?[0-9]{{1,10}})", w):
        low, high = int(m[2]), int(m[3])
        _check(-10**9 <= low <= high <= 10**9)
        return 7, {"kind": "numbers", "count": _bounded(m[1], 1, 512), "low": low, "high": high}
    bases = r"(binary|decimal|octal|hex(?:adecimal)?|base [0-9]{1,2})"
    if m := _match(rf"(?:convert|express|write) (-?[a-z0-9]{{1,128}}) from {bases} (?:to|in|into) {bases}", w):
        numbers = {"binary": 2, "decimal": 10, "octal": 8, "hex": 16, "hexadecimal": 16}
        source, dest = [int(v[5:]) if v.lower().startswith("base ") else numbers[v.lower()] for v in (m[2], m[3])]
        _check(2 <= source <= 36 and 2 <= dest <= 36 and source != dest)
        _check(all(ch in "0123456789abcdefghijklmnopqrstuvwxyz"[:source] for ch in m[1].lower().lstrip("-")))
        return 12, {"kind": "number", "value": m[1], "from": source, "to": dest}
    if m := _match(r"(?:draw|show|analyze|analyse|solve|calculate the area of|find the angles of) (?:a |me a |the )?triangle with sides (.+)", w):
        a, b, c = _series(m[1], 3, 3)
        _check(.01 <= min(a, b, c) and max(a, b, c) <= 1e4 and abs(a - b) < c < a + b,
               "Choose three positive sides that can form a triangle.")
        return 126, {"a": a, "b": b, "c": c}
    if m := _match(r"(differentiate|integrate|find the derivative of|find the integral of) (.+?)(?: with respect to x)?", w):
        op = "integrate" if "integ" in m[1].lower() else "differentiate"
        return 441, {"operation": op, "coefficients": _polynomial(m[2], 16)}
    if m := _match(rf"(?:find|calculate|compute) (?:a |the )?(root|minimum) of (.+?) (?:from|between) ({_DEC}) (?:and|to) ({_DEC})", w):
        coefficients = _polynomial(m[2], 8)
        low, high = _number(m[3]), _number(m[4])
        _check(-100 <= low < high <= 100 and len(coefficients) > 1)
        if m[1].lower() == "minimum":
            _check(len(coefficients) == 3 and coefficients[2] > 0)
        return 442, {"coefficients": coefficients, "operation": m[1].lower(), "low": low, "high": high}
    if m := _match(rf"(?:plot|graph|chart) (?:y ?= ?)?(.+?) (?:from|between) (?:x ?= ?)?({_DEC}) (?:and|to) ({_DEC})", w):
        coefficients = _polynomial(m[1], 2)
        low, high = _number(m[2]), _number(m[3])
        _check(-10000 <= low < high <= 10000 and len(coefficients) > 1)
        c, b, a = (coefficients + [0])[:3]
        return 125, {"a": a, "b": b, "c": c, "minimum": low, "maximum": high}
    if m := _match(r"(?:draw|show|illustrate) (?:me )?(?:a |the )?(?:diagram of (?:a )?)?(water|carbon dioxide) molecule", w):
        return 452, {"molecule": m[1].lower()}
    if m := _match(rf"(?:simulate|show|calculate) (?:a |the )?(?:single[- ]?)?qubit rotation (?:by|of|through) ({_DEC}) degrees?", w):
        angle = _number(m[1])
        _check(-360 <= angle <= 360)
        return 451, {"lesson": "rotate", "angle_degrees": angle}


def parse(text: str, names: list[str]) -> tuple[int, dict] | None:
    """Resolve a single supported request. Return None for all other grammars."""
    try:
        request = _Request(text, names)
    except _Unrecognized:
        return None
    from .office_language_everyday import selected, spoken
    parsers = ((_convert, _documents, _file_ops, selected, _knowledge) if names else
               (_personal, _writing, _financial, _tables, _numeric, spoken))
    for parser in parsers:
        try:
            result = parser(request)
        except _Unrecognized:
            continue
        if result is not None:
            return result
    if not names and _match(rf"{_DO} (?:draft )?(?:[a-z]{{3}} )?(?:invoice|quotation|quote)(?: for {_Q})?", request.words):
        raise ActionError("Specify the recipient in quotes, three-letter currency, quantity, unit price and tax rate.")
    return None
