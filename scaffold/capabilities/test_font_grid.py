"""HIVE-691..695 on tiny fonts built here, and on damaged ones."""
import io

import pytest

pytest.importorskip("fontTools")

from fontTools.ttLib import TTFont  # noqa: E402

from . import font_grid  # noqa: E402
from .core import Blocked  # noqa: E402
from .execution import execute  # noqa: E402
from .operations import get_tool  # noqa: E402
from .test_planning import BAD, solve, tamper_is_caught  # noqa: E402


def font(tmp_path, name="font.ttf", **options):
    (tmp_path / name).write_bytes(font_grid.sample_font(**options))
    return name


def test_691_a_missing_box_junction_asks_for_a_fallback(tmp_path):
    (tmp_path / "palette.txt").write_text("A\u2500\n\u253c", "utf-8")
    data = {"font": font(tmp_path, characters="A\u2500"), "inventory": "palette.txt"}
    out = solve(691, tmp_path, data, "missing-characters.json")
    assert [m["code"] for m in out["missing"]] == ["U+253C"] and out["fallback_needed"]
    assert out["checked"] == 3 and out["present"] == 2
    tamper_is_caught(691, tmp_path, data, "missing-characters.json", lambda o: o.update(missing=[]))


def test_692_flags_the_double_width_symbol_and_exempts_a_combining_mark(tmp_path):
    data = get_tool("HIVE-692").example(tmp_path)
    out = solve(692, tmp_path, data, "monospace-audit.json")
    assert [(b["code"], b["kind"], b["cells"]) for b in out["breaking"]] == [("U+4E00", "double width", 2.0)]
    assert out["exempt_combining"] == ["U+0301"] and out["audited"] == 4
    tamper_is_caught(692, tmp_path, data, "monospace-audit.json", lambda o: o.update(breaking=[]))


def test_692_never_guesses_the_cell(tmp_path):
    with pytest.raises(ValueError, match="not guessed"):
        execute(get_tool("HIVE-692"), {"font": font(tmp_path)}, tmp_path)


def test_693_same_name_different_versions_stay_apart(tmp_path):
    data = {"fonts": [font(tmp_path, "old.ttf"), font(tmp_path, "new.ttf", version="2.000"),
                      font(tmp_path, "other.ttf", family="Other")]}
    out = solve(693, tmp_path, data, "font-identity.json")
    assert [r["version"] for r in out["fonts"]] == ["Version 1.000", "Version 2.000", "Version 1.000"]
    (clash,) = out["conflicts"]
    assert clash["files"] == ["old.ttf", "new.ttf"] and clash["told_apart_by_version"]
    tamper_is_caught(693, tmp_path, data, "font-identity.json", lambda o: o.update(conflicts=[]))


def test_694_pins_the_axis_and_matches_hand_computed_widths(tmp_path):
    data = {"font": font(tmp_path, variable=True), "axes": {"wght": 650}, "rights": "owned"}
    original = (tmp_path / "font.ttf").read_bytes()
    out = solve(694, tmp_path, data, "instance.json")
    # 600 units at weight 400, 800 at 900, so 700 half way
    assert {k["advance"] for k in out["key_widths"]} == {700} and out["removed_name_ids"] in ([], [256], [256, 257])
    made = TTFont(io.BytesIO((tmp_path / "static-font.ttf").read_bytes()))
    assert "fvar" not in made and "gvar" not in made and made["hmtx"]["uni0041"][0] == 700
    assert made["name"].getDebugName(13) == "Free to test with"
    assert (tmp_path / "font.ttf").read_bytes() == original
    tamper_is_caught(694, tmp_path, data, "instance.json", lambda o: o["key_widths"][0].update(advance=600))


def test_694_refuses_unpinned_axes_fixed_fonts_and_unstated_rights(tmp_path):
    name = font(tmp_path, variable=True)
    tool = get_tool("HIVE-694")
    for data, error, words in (({"axes": {}, "rights": "owned"}, ValueError, "every axis: wght 100 to 900"),
                               ({"axes": {"wght": 950}, "rights": "owned"}, ValueError, "Stay within"),
                               ({"axes": {"wght": 400}}, Blocked, "owned, licensed")):
        with pytest.raises(error, match=words):
            execute(tool, {"font": name, **data}, tmp_path)
    with pytest.raises(ValueError, match="variable font"):
        execute(tool, {"font": font(tmp_path, "fixed.ttf"), "axes": {"wght": 400}, "rights": "owned"}, tmp_path)


def test_695_keeps_what_was_asked_and_every_licence_record(tmp_path):
    data = {"font": font(tmp_path), "characters": "0123:\u253c", "rights": "licensed"}
    original = (tmp_path / "font.ttf").read_bytes()
    out = solve(695, tmp_path, data, "manifest.json")
    assert "".join(r["character"] for r in out["retained"]) == "0123:"
    assert [m["code"] for m in out["missing"]] == ["U+253C"]
    assert out["saved_bytes"] == len(original) - (tmp_path / "companion-font.ttf").stat().st_size > 0
    made = TTFont(io.BytesIO((tmp_path / "companion-font.ttf").read_bytes()))
    assert sorted(made.getBestCmap()) == sorted(map(ord, "0123:"))
    for number in (0, 1, 5, 13):
        assert made["name"].getDebugName(number)
    assert out["removed_name_ids"] == [] and (tmp_path / "font.ttf").read_bytes() == original
    tamper_is_caught(695, tmp_path, data, "manifest.json", lambda o: o.update(missing=[]))


@pytest.mark.parametrize("flags,words", [(0x0100, "forbids subsetting"), (0x0002, "restricted"),
                                         (0x0200, "bitmap")])
def test_695_refuses_forbidding_embedding_flags(tmp_path, flags, words):
    data = {"font": font(tmp_path, fs_type=flags), "characters": "012", "rights": "licensed"}
    with pytest.raises(Blocked, match=words):
        execute(get_tool("HIVE-695"), data, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["font.ttf"]


def test_695_preview_and_print_fonts_may_be_subset(tmp_path):
    data = {"font": font(tmp_path, fs_type=0x0004), "characters": "012", "rights": "licensed"}
    assert solve(695, tmp_path, data, "manifest.json")["embedding_flags"] == 4


def test_it_never_overwrites_the_input(tmp_path):
    name = font(tmp_path, "companion-font.ttf")
    original = (tmp_path / name).read_bytes()
    with pytest.raises((ValueError, Blocked)):
        execute(get_tool("HIVE-695"), {"font": name, "characters": "01", "rights": "owned"}, tmp_path)
    assert (tmp_path / name).read_bytes() == original


@pytest.mark.parametrize("number", range(691, 696))
def test_damaged_and_empty_inputs_are_refused_and_write_nothing(tmp_path, number):
    good = font_grid.sample_font(variable=True)
    (tmp_path / "cut.ttf").write_bytes(good[:200])
    (tmp_path / "empty.ttf").write_bytes(b"")
    (tmp_path / "text.ttf").write_bytes(b"not a font at all")
    for name in ("cut.ttf", "empty.ttf", "text.ttf", "../font.ttf", None):
        data = {"font": name, "fonts": [name], "characters": "A", "cell_width": 600, "axes": {"wght": 400},
                "rights": "owned"} if name else {}
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cut.ttf", "empty.ttf", "text.ttf"]
