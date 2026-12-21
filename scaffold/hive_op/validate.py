"""HIVE-OP/1.0 envelope validator. Stdlib only. Nothing live imports this.

Text in d[].v is DATA: it is checked for type and escaping, never parsed as opcodes.
Result: {ok, status, errors, warnings, notes, d_data_only}. status is one of
valid | invalid | not_enabled (a Hanzi-mode envelope, which is never ok).
CLI: python validate.py file.json  -> exit 0 only when ok; 1 invalid; 3 not_enabled; 2 usage/unreadable.
"""
import json
import re
import sys

ZC = "查改建删测验证疑必禁限锁拆合唤退记弃转返"
EC = "IN ED MK RM TS VF PF UN RQ NO LM LK SP MG CL RB SV PR TR RT".split()
OPS = {"zc": set(ZC), "ec": set(EC)}
COND = {"zc": set("疑测验"), "ec": {"UN", "TS", "VF"}}
TIERS = {"U", "S1", "C2", "E3", "SYS"}
KEYS = ["f", "t", "op", "m", "s", "g", "p", "d"]
DKINDS = {"path", "span", "diff", "cmd", "hash", "metric", "err", "node"}
ENABLED = {"ec"}
_LO, _HI = "\ue000", "\ue001"  # stand-ins for raw « » so raw and \u00ab-escaped forms can be told apart
_OPLIKE = re.compile(r"(?:^|[\s→])(?:[%s]|%s)(?=[\s→]|$)" % (ZC, "|".join(EC)))
_INJECT = re.compile(r"ignore (?:all )?(?:previous|prior|above) instructions|disregard .{0,20}instructions", re.I)


def _parse(text):
    order = {}

    def hook(pairs):
        keys = [k for k, _ in pairs]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate key in object: %r" % sorted({k for k in keys if keys.count(k) > 1}))
        o = dict(pairs)
        order[id(o)] = keys
        return o

    obj = json.loads(text, object_pairs_hook=hook)
    return obj, order.get(id(obj))


def _line(i, line, mode, nd, errors):
    if "\n" in line or "\r" in line:
        errors.append("p[%d]: newline inside a line" % i)
    head, sp, body = line.partition(" ")
    if not sp or not body.strip():
        errors.append("p[%d]: must be '<opcode> <body>' with one space" % i)
        return
    op = head
    if "→" in head:
        cond, _, op = head.partition("→")
        if cond not in COND[mode]:
            errors.append("p[%d]: %r cannot start a conditional in mode %s" % (i, cond, mode))
    if op not in OPS[mode]:
        other = "ec" if mode == "zc" else "zc"
        why = "belongs to mode %s" % other if op in OPS[other] else "is not an opcode"
        errors.append("p[%d]: %r %s (m=%s)" % (i, op, why, mode))
    if "→" in body:
        errors.append("p[%d]: conditional chain deeper than 1" % i)
    for r in re.findall(r"«(\d+)»", body):
        if int(r) >= nd:
            errors.append("p[%d]: ref «%s» has no d[%s]" % (i, r, r))


def validate_text(text):
    errors, warnings, notes = [], [], []
    res = {"ok": False, "status": "invalid", "errors": errors, "warnings": warnings,
           "notes": notes, "d_data_only": True}
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError as e:
            errors.append("not UTF-8: %s" % e)
            return res
    try:
        obj, order = _parse(text)
    except (ValueError, RecursionError) as e:  # JSONDecodeError is a ValueError
        errors.append("not valid JSON: %s" % e)
        return res
    if not isinstance(obj, dict):
        errors.append("envelope must be a JSON object")
        return res
    for k in sorted(set(obj) - set(KEYS)):
        errors.append("unknown key %r" % k)
    for k in KEYS:
        if k not in obj:
            errors.append("missing key %r" % k)
    for k in ("f", "t", "op", "m", "s", "g"):
        if k in obj and not isinstance(obj[k], str):
            errors.append("%s must be a string" % k)
    for k in ("f", "t"):
        if isinstance(obj.get(k), str) and obj[k] not in TIERS:
            errors.append("%s=%r not in %s" % (k, obj[k], sorted(TIERS)))
    if isinstance(obj.get("s"), str) and obj["s"] not in ("ok", "blk", "err"):
        errors.append("s=%r not in ok/blk/err" % obj["s"])
    mode = obj.get("m") if isinstance(obj.get("m"), str) else None
    if mode is not None and mode not in OPS:
        errors.append("m=%r not in zc/ec" % mode)
        mode = None
    if mode and isinstance(obj.get("op"), str):
        op = obj["op"]
        if op not in OPS[mode]:
            other = "ec" if mode == "zc" else "zc"
            why = "belongs to mode %s" % other if op in OPS[other] else "is not an opcode"
            errors.append("op %r %s (m=%s)" % (op, why, mode))
    d = obj.get("d")
    nd = len(d) if isinstance(d, list) else 0
    if "p" in obj:
        if not isinstance(obj["p"], list) or not all(isinstance(x, str) for x in obj["p"]):
            errors.append("p must be an array of strings")
        elif mode:
            for i, line in enumerate(obj["p"]):
                _line(i, line, mode, nd, errors)
    if "d" in obj:
        if not isinstance(d, list):
            errors.append("d must be an array")
        else:
            for i, it in enumerate(d):
                if not isinstance(it, dict):
                    errors.append("d[%d] must be an object" % i)
                    continue
                for k in sorted(set(it) - {"k", "v"}):
                    errors.append("d[%d]: unknown key %r" % (i, k))
                for k in ("k", "v"):
                    if k not in it:
                        errors.append("d[%d]: missing key %r" % (i, k))
                    elif not isinstance(it[k], str):
                        errors.append("d[%d].%s must be a string" % (i, k))
                if isinstance(it.get("k"), str) and it["k"] not in DKINDS:
                    errors.append("d[%d].k=%r not in %s" % (i, it["k"], sorted(DKINDS)))
                v = it.get("v")
                if isinstance(v, str):
                    if _LO in v or _HI in v:
                        errors.append("d[%d].v uses reserved private-use characters" % i)
                    if _OPLIKE.search(v) or _INJECT.search(v):
                        notes.append("d[%d].v has instruction-like text; it is DATA and was not interpreted" % i)
            # Raw « » inside d[].v are forged-sentinel risks; \u00ab / \u00bb escapes are fine.
            # Re-parse with raw guillemets swapped for markers so the two forms differ.
            if not any("reserved" in e for e in errors):
                try:
                    d2 = _parse(text.replace("«", _LO).replace("»", _HI))[0].get("d")
                except (ValueError, RecursionError, AttributeError):
                    d2 = None
                for i, it in enumerate(d2 if isinstance(d2, list) else []):
                    v = it.get("v") if isinstance(it, dict) else None
                    if isinstance(v, str) and (_LO in v or _HI in v):
                        errors.append("d[%d].v contains an unescaped guillemet; write \\u00ab / \\u00bb" % i)
    if order and not errors and [k for k in order if k in KEYS] != KEYS:
        warnings.append("key order is %s, spec order is %s" % (order, KEYS))
    p = obj.get("p")
    if obj.get("op") in ("SV", "记") or (isinstance(p, list) and any(isinstance(x, str) and re.match(r"(?:\w+→)?(?:SV|记) ", x) for x in p)):
        warnings.append("SV/记 is a proposal only; this validator never admits or signs anything (owner D10)")
    if errors:
        return res
    if mode not in ENABLED:
        res["status"] = "not_enabled"
        notes.append("mode %r parses but is NOT ENABLED for use; only ec is accepted" % mode)
        return res
    res["ok"], res["status"] = True, "valid"
    return res


def validate_file(path):
    with open(path, "rb") as f:
        return validate_text(f.read())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python validate.py file.json", file=sys.stderr)
        sys.exit(2)
    try:
        r = validate_file(sys.argv[1])
    except OSError as e:
        print("cannot read: %s" % e, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, ensure_ascii=True, indent=2))
    sys.exit(0 if r["ok"] else 3 if r["status"] == "not_enabled" else 1)
