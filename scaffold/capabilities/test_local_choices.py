"""Only the installed private CPU ranker can suggest an inert Linux tool call."""
import json

import pytest

from scaffold.capabilities import inference as model
from scaffold.capabilities.core import Blocked


@pytest.mark.parametrize("index, expected", list(enumerate(["triposr", "tesseract-5.4-eng", "HIVE-004"])))
def test_fixed_choices(monkeypatch, tmp_path, index, expected):
    def rank(name, settings, folder, **kwargs):
        assert name == "qwen3-reranker-0.6b"
        assert len(settings["documents"]) == 3
        assert settings["query"] == "Request"
        scores = [.01, .02, .03]
        scores[index] = .96
        return json.dumps({"scores": scores, "ranking": sorted(range(3), key=scores.__getitem__, reverse=True)}).encode()
    monkeypatch.setattr(model.creator, "invoke", rank)
    report = model._rank_choice({"prompt": "Request"}, tmp_path)
    assert report["suggestion"] == expected and report["executed"] is False
    assert model._call_choice(json.dumps(report["call"])) == expected
    assert report == model._choice_report(report["scores"])


@pytest.mark.parametrize("scores", [[.12, .10, .06], [.88, .81, .01], [.95, .95, .01]])
def test_no_weak_or_tied_choices(scores):
    with pytest.raises(Blocked):
        model._choice_report(scores)


def test_invalid_ranking(monkeypatch, tmp_path):
    monkeypatch.setattr(model.creator, "invoke", lambda *a, **kw: b'{"scores":[1,0,0],"ranking":[1,2,0]}')
    with pytest.raises(ValueError):
        model._rank_choice({"prompt": "Request"}, tmp_path)
