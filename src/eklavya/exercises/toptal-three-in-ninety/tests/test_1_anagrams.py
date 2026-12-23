from screen.anagrams import group


def test_groups():
    assert group(["tea", "tan", "eat", "bat", "ant"]) == [["tea", "eat"], ["tan", "ant"], ["bat"]]


def test_case_signs_and_repeats():
    assert group(["Dormitory", "dirty room!", "x", "Dormitory", "?!"]) == [["Dormitory", "dirty room!"], ["x"]]
