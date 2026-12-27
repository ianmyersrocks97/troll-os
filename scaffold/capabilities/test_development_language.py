"""English requests reach bounded, offline development tools without importing user code."""
import json
import pytest

from scaffold.creative.design import ActionError
from . import development, development_language

PROMPTS = {
    161: "Run function points using x times 2 plus 1 for 0, 2 and 4",
    162: "Edit function points to return x plus 1",
    163: "Build a native calculator that multiplies x by 3 and adds 2",
    164: "Make a local Git history from two revisions",
    165: "Format this function with inputs -3, 0 and 5",
    166: "Lock my dependencies using this manifest",
    167: "Test my function with -4 gives 4, 0 gives 1 and 12 gives 25",
    168: "Debug my function on line 2 for input -4",
    169: "Profile my function for -4, 0 and 12",
    170: "Measure coverage for my function for -4, 0 and 12",
    171: "Package my function for -4, 0 and 12",
    172: "Generate function count using x plus 2 with tests 0 gives 2 and 4 gives 6",
    173: 'Fix division by zero in this function returning -1 at zero, test inputs 0, 3 from trace "In points ZeroDivisionError"',
    174: "Write unit tests for function count using x plus 2 with tests 0 gives 2 and 4 gives 6",
    175: "Rename the argument of my function to value for 1 and 2",
    176: "Optimize lookups for 1, 2 and 3 with queries 2 and 5",
    177: "Review my dependencies against these advisories",
    178: "Combine two functions x plus 2 then x times 3 for 0 and 1",
    179: "Migrate my function for -3 and 5",
    180: "Build a calculator release points using x plus 2 with tests 0 gives 2 and 4 gives 6",
}
TOOLS = {tool.number: tool for tool in development.TOOLS}


def selections(number, folder):
    data = TOOLS[number].example(folder)
    if number in (166, 177):
        (folder / "manifest.json").write_text(json.dumps(data), encoding="utf8")
    if number == 164:
        return ["before.txt", "after.txt"]
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.parametrize("number", range(161, 181))
def test_english_operation(number, tmp_path):
    names = selections(number, tmp_path)
    phrase = "Could you please " + PROMPTS[number] + "?"
    case = development_language.parse(phrase, names)
    assert case and case[0] == number
    args = case[1]
    if number == 163:
        assert args == {"multiplier": 3, "offset": 2}
        return  # Native compiler proof is separate from the offline unit suite.
    if number == 164:
        assert args == {"before": "before.txt", "after": "after.txt"}
        return  # Git is an optional host tool.
    originals = {name: (tmp_path / name).read_bytes() for name in names}
    result = TOOLS[number].run(args, tmp_path)
    assert TOOLS[number].verify(args, result, tmp_path)
    assert all((tmp_path / name).read_bytes() == content for name, content in originals.items())


@pytest.mark.parametrize("phrase,names", [
    ("Run function points using eval(x) for 2", []),
    ("Run function x + 1 for 1, 2 then send my password", []),
    ("Build a native calculator that multiplies x by 100001", []),
    ("Run function points using x + 1 for 1000001", []),
    ("Edit function points to return os.system(x)", ["foo.py"]),
    ("Test my function with 1 gives 1 and 1 gives 2", ["foo.py"]),
    ("Please execute the script", ["foo.py"]),
    ("Test my function with 1 gives 2", ["one.py", "two.py"]),
    ("Optimize lookups for 1, 2 with queries 3, 4, 5 then upload", []),
    ("Lock my dependencies using this manifest", ["one.json", "two.json", "foo.py"]),
    ("Lock my dependencies using this manifest", ["file.json"]),
    ("Review my dependencies against these advisories", ["foo.py", "foo.txt"]),
    ("Make a local Git history from two revisions", ["before.txt"]),
])
def test_no_unbounded_request(phrase, names):
    try:
        result = development_language.parse(phrase, names)
    except ActionError:
        return
    assert result is None


@pytest.mark.parametrize("number", (166, 177))
def test_selected_manifest_is_only_an_input(number, tmp_path):
    selections(number, tmp_path)
    args = {"manifest": "manifest.json"}
    raw = (tmp_path / "manifest.json").read_text(encoding="utf8")
    (tmp_path / "manifest.json").write_text(json.dumps({**json.loads(raw), "run": "anything"}), encoding="utf8")
    for bad in (args, {"manifest": "../manifest.json"}, {**args, "modules": []}):
        with pytest.raises(ValueError):
            development.operation(number, bad, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest.json", "policy.py"]
