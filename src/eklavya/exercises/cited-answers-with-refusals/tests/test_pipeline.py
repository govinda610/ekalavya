import json
from pathlib import Path

import pytest

from answers.pipeline import Answer, Pipeline, Search, load
from fakes.model import FakeModel

RULES = Path("data/rules.txt").read_text()


def test_articles():
    articles = load(RULES)
    assert sorted(a["id"] for a in articles) == list("123456") and articles[0]["title"] == "Licence"
    [deposits] = [a for a in articles if a["id"] == "5"]
    assert "three hundred" in deposits["text"] and "Article" not in deposits["text"], "the newer version counts"


@pytest.mark.concept("Baseline RAG pipeline: retrieve, augment, generate")
def test_search():
    search = Search(load(RULES))
    ids = lambda q, k=3: [a["id"] for a in search.top(q, k)]
    assert ids("Deposit?")[0] == "5" and ids("accident", 1) == ["6"] and ids("Who is it for") == []
    assert ids("life jackets")[0] == "3" and len(ids("boat harbour engine office", 2)) == 2


def test_an_answer_with_its_source():
    answer = Pipeline(RULES, FakeModel()).ask("When is the deposit returned?")
    assert answer.sources == ["5"] and "five days" in answer.text


def test_no_article_no_model():
    model = FakeModel()
    assert Pipeline(RULES, model).ask("dogs?") == Answer(None, []) and model.prompts == []


@pytest.mark.parametrize("lie", [
    "ANSWER: Two years.\nQUOTE: The licence is valid for two years.\nSOURCE: 1",
    "ANSWER: Three years.\nQUOTE: The licence is valid for three years.\nSOURCE: 99",
    "ANSWER: Three years.\nQUOTE: The licence is valid for three years.\nSOURCE: 4",
    "ANSWER: Three years.\nSOURCE: 1", "UNKNOWN", "Three years, I think."])
def test_what_cannot_be_checked_is_not_said(lie):
    assert Pipeline(RULES, FakeModel({"licence": lie})).ask("How long is the licence valid?").text is None


def test_a_quote_over_a_line_break_is_fine():
    good = "ANSWER: Three years.\nQUOTE: The licence is valid for three years.\nSOURCE: 1"
    assert Pipeline(RULES, FakeModel({"licence": good})).ask("How long is the licence valid?") == Answer("Three years.", ["1"])


def test_the_questions_file_keeps_its_shape():
    questions = json.loads(Path("data/questions.json").read_text())
    assert all(set(q) == {"question", "source"} for q in questions)
