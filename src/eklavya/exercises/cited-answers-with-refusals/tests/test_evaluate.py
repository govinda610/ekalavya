import json
from pathlib import Path

import pytest

from answers.evaluate import evaluate
from answers.pipeline import Answer, Pipeline
from fakes.model import FakeModel


@pytest.mark.concept("RAG evaluation: recall@k, MRR, nDCG, and RAGAS")
def test_the_numbers():
    questions = [{"question": "a", "source": "1"}, {"question": "b", "source": "2"}, {"question": "c", "source": None},
                 {"question": "d", "source": None}]
    replies = {"a": Answer("x", ["1"]), "b": Answer("x", ["3"]), "c": Answer(None, []), "d": Answer("x", ["1"])}
    assert evaluate(questions, lambda q: replies[q]) == {
        "answered_right": 0.5, "refused_right": 0.5, "wrong": 0.5, "failures": ["b", "d"]}


def test_the_whole_thing_on_the_given_questions():
    rules, questions = Path("data/rules.txt").read_text(), json.loads(Path("data/questions.json").read_text())[:7]
    result = evaluate(questions, Pipeline(rules, FakeModel()).ask)
    assert result["wrong"] == 0 and result["answered_right"] >= 0.8 and result["refused_right"] == 1, result
