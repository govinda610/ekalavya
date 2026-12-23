import json

import pytest

from fakes.model import FakeModel
from invoices.extract import ExtractionFailed, extract
from tests.test_check import GOOD, TEXT


def test_clean_json():
    model = FakeModel(json.dumps(GOOD))
    assert extract(TEXT, model) == GOOD and TEXT in model.prompts[0]


@pytest.mark.parametrize("wrap", ["```json\n%s\n```", "Sure! Here it is:\n%s\nAnything else?", "Use {curly} braces: %s"])
def test_json_with_something_around_it(wrap):
    assert extract(TEXT, FakeModel(wrap % json.dumps(GOOD))) == GOOD


@pytest.mark.concept("Structured and constrained decoding for JSON and grammars")
def test_a_bad_answer_is_sent_back_with_its_problems():
    bad = json.dumps({**GOOD, "currency": "YEN", "total_cents": "65"})
    model = FakeModel(bad, json.dumps(GOOD))
    assert extract(TEXT, model) == GOOD
    assert bad in model.prompts[1] and TEXT in model.prompts[1]
    assert "currency" in model.prompts[1] and "total_cents" in model.prompts[1]


def test_it_gives_up_and_says_why():
    model = FakeModel("no idea", "still no idea", json.dumps({**GOOD, "total_cents": 1}))
    with pytest.raises(ExtractionFailed) as e:
        extract(TEXT, model, repairs=2)
    assert len(model.prompts) == 3 and [p.split(":")[0] for p in e.value.problems] == ["total_cents"]
