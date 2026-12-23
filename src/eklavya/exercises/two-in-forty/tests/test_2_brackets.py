import pytest

from pair.problems import longest_valid


@pytest.mark.concept("DS&A: dynamic programming patterns")
@pytest.mark.parametrize("text, answer", [
    ("(()", (1, 2)), (")()())", (1, 4)), ("", (0, 0)), ("((((", (0, 0)), ("()(())", (0, 6)), ("()(()", (0, 2)),
])
def test_examples(text, answer):
    assert longest_valid(text) == answer
