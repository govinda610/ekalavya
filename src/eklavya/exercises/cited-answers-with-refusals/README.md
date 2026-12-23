# Answers with sources, or no answer

A regulator publishes its rules as numbered articles. Build a service that answers questions about them, quotes the article it relies on, and says that it does not know when the rules do not say. A wrong answer is worse than none.

This is the most common take-home for AI engineers. Reviewers look at the evaluation first.

## Your job

1. Write the ingestion, search and `ask` in `src/answers/pipeline.py`, and `evaluate` in `src/answers/evaluate.py`. Run the tests with **Run tests**.
2. Fill in `NOTES.md`: decisions, your evaluation results, and what you left out. It is graded.
3. Extend `data/questions.json` with at least five questions of your own, at least two of them unanswerable. Say in the notes what they test.

Two and a half hours. No network and no libraries: the model is a stand-in (`fakes/model.py`) that answers from the text you give it, and sometimes makes things up, like the real ones.

## Rules

1. `load(text)` splits the rules into articles. An article starts with a line `Article 12. Title`. It returns `{"id": "12", "title", "text"}` for each; `text` has no title line and no blank lines at its ends. Loading the same rules again gives the same result, and a second version of an article (same number later in the text) replaces the first.
2. `Search(articles).top(question, k)` returns up to `k` articles, best first, never one without any shared word. Common words (`STOPWORDS`) do not count, a rare word counts more than a frequent one, and a word in the title counts double. Upper and lower case and a final "s" make no difference.
3. `ask(question)` gives the model the best articles and returns `Answer(text, sources)`. `sources` are article ids.
4. The model answers `ANSWER: ...`, `QUOTE: ...`, `SOURCE: 12`. The answer is only used if the source is one of the articles that were sent, and the quote stands in that article word for word (spaces and line breaks may differ). Otherwise the result is `Answer(None, [])`, as it is if the search finds nothing (then the model is not called) or the model says `UNKNOWN`.
5. `evaluate(questions, ask)` takes `{"question", "source"}` (`null` if the rules do not say) and returns the shares `answered_right` (of the answerable ones: answered with the right source), `refused_right` (of the unanswerable ones) and `wrong` (of all: answered although it should not have been, or with a wrong source), and `failures`, the questions that went wrong in any way.
