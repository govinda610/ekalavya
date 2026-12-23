def evaluate(questions: list[dict], ask) -> dict:
    """Shares of right answers, right refusals and wrong answers, and the questions that failed."""
    answerable = [q for q in questions if q["source"] is not None]
    others = [q for q in questions if q["source"] is None]
    right = refused = wrong = 0
    failures = []
    for q in questions:
        answer = ask(q["question"])
        if answer.text is None:
            ok = q["source"] is None
            refused += ok
        else:
            ok = answer.sources == [q["source"]]
            right += ok
            wrong += not ok
        if not ok:
            failures.append(q["question"])
    share = lambda n, of: n / len(of) if of else 0.0
    return {"answered_right": share(right, answerable), "refused_right": share(refused, others),
            "wrong": share(wrong, questions), "failures": failures}
