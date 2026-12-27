"""New English phrases must use the same consent, execution and verification as typed records."""
import json

import pytest

from scaffold.creative.design import ActionError
from .business_language import parse, _REQUESTS, _PERMISSION, _RECONCILE
from .productivity import TOOLS

BUSINESS = {t.number: t for t in TOOLS if t.number in _REQUESTS}
PERMISSIONED = {481, 485, 496, 500}
PROMPTS = {
    481: _PERMISSION + ". Deduplicate my customer list by email",
    482: "Prepare a sales quote from this order",
    485: _PERMISSION + ". Prepare an unpaid address proof from my order",
    486: "Check this appointment list for conflicts",
    488: "Check this monthly trial balance",
    490: "Fill an application draft from this form",
    491: "Summarize my survey answers",
    492: "Draft product copy from these facts",
    493: "Sort my support tickets using these policies",
    495: "Check my itinerary for travel conflicts",
    496: _PERMISSION + ". List the observations in these records by date",
    497: "Compare the two contract versions in this file",
    498: "Check these competitor quotes against their sources",
    499: "Build a launch plan from my project file",
    500: _RECONCILE + ". Reconcile these orders against the stock copy",
}
SPOKEN = {
    491: 'Create a survey called "Workshop" asking "Was this useful?" with options "Yes" or "No"',
    492: 'Write a compact description for "Tea cup" using "Stoneware" and "Blue glaze"',
    497: 'Compare this clause in "Sample region" from "Deliver today" to "Deliver tomorrow"',
}


def file_data(number, root):
    records = BUSINESS[number].example(root)
    return {k: v for k, v in records.items() if k not in ("authorized", "view", "grants", "expected")}


@pytest.mark.parametrize("n", sorted(PROMPTS))
def test_chosen_records(n, tmp_path):
    name = "data.json"
    path = tmp_path / name
    raw = json.dumps(file_data(n, tmp_path)).encode()
    path.write_bytes(raw)
    number, args = parse("Please " + PROMPTS[n], [name])
    assert number == n
    tool = BUSINESS[n]
    result = tool.run(args, tmp_path)
    assert tool.verify(args, result, tmp_path)
    assert path.read_bytes() == raw
    assert "data.json" not in result["files"]
    # A later verification must not quietly consume a substituted file.
    path.write_text('{"authorized":true}')
    assert not tool.verify(args, result, tmp_path)


@pytest.mark.parametrize("n", sorted(SPOKEN))
def test_spoken_records(n, tmp_path):
    number, args = parse(SPOKEN[n], [])
    assert number == n
    result = BUSINESS[n].run(args, tmp_path)
    assert BUSINESS[n].verify(args, result, tmp_path)
    if n == 492:
        content = (tmp_path/"product-draft.txt").read_text(encoding="utf-8")
        assert "Tea cup" in content and "Stoneware" in content and "Blue glaze" in content


@pytest.mark.parametrize("n", sorted(PERMISSIONED))
def test_text_is_the_authority(n, tmp_path):
    with pytest.raises(ActionError):
        parse(PROMPTS[n].partition(". ")[2], ["data.json"])
    _, args = parse(PROMPTS[n], ["data.json"])
    raw = file_data(n, tmp_path)
    (tmp_path/"data.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError):
        BUSINESS[n].run({"business_file": "data.json"}, tmp_path)
    raw["grants" if n == 500 else "authorized"] = args.get("grants", True)
    (tmp_path/"data.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError):
        BUSINESS[n].run(args, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path/"data.json"]


@pytest.mark.parametrize("n", sorted(PROMPTS))
def test_no_second_action_or_hidden_source(n, tmp_path):
    prompt = PROMPTS[n]
    assert parse(prompt + " then publish it", ["a.json"]) is None
    assert parse("Do not " + prompt, ["a.json"]) is None
    for names in (["x.txt"], ["a.json", "b.json"]):
        with pytest.raises(ActionError):
            parse(prompt, names)
    for blob in (b'{"publish":true}', b'{"fields":[],"fields":[]}', b"{}", b"[]", b"x" * 524289):
        (tmp_path/"a.json").write_bytes(blob)
        with pytest.raises(ValueError):
            BUSINESS[n].run(parse(prompt, ["a.json"])[1], tmp_path)
    assert not list(tmp_path.glob(".office-*"))
