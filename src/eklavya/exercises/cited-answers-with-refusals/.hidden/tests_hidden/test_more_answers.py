from answers.evaluate import evaluate
from answers.pipeline import Answer, Pipeline, Search, load
from fakes.model import FakeModel

RULES = """Preamble that belongs to no article.

Article 10. Noise
Music ends at ten. See Article 2. for the rest.

Article 2. Rest
Quiet hours are from ten to six.
"""


def test_a_reference_inside_a_sentence_is_not_an_article():
    articles = load(RULES)
    assert [a["id"] for a in articles] == ["10", "2"] and "See Article 2." in articles[0]["text"]
    assert load("") == [] and load("no articles here") == []


def test_rare_words_count_more_and_titles_double():
    search = Search([{"id": "1", "title": "Boats", "text": "boat boat"}, {"id": "2", "title": "Other", "text": "boat anchor"},
                     {"id": "3", "title": "Anchors", "text": "boat"}])
    assert [a["id"] for a in search.top("ANCHOR boats", 3)] == ["3", "2", "1"]


def test_only_what_was_sent_can_be_a_source():
    articles = "\n".join(f"Article {i}. Boats\nBoats rule number {i}." for i in range(1, 9))
    lie = "ANSWER: x\nQUOTE: Boats rule number 8.\nSOURCE: 8"
    assert Pipeline(articles, FakeModel({"boat": lie}), k=2).ask("boats?") == Answer(None, [])


def test_an_empty_quote_is_no_quote():
    assert Pipeline(RULES, FakeModel({"music": 'ANSWER: Ten.\nQUOTE: ""\nSOURCE: 10'})).ask("When does music end?").text is None


def test_evaluate_with_only_one_kind():
    r = evaluate([{"question": "a", "source": None}], lambda q: Answer(None, []))
    assert r == {"answered_right": 0.0, "refused_right": 1.0, "wrong": 0.0, "failures": []}
