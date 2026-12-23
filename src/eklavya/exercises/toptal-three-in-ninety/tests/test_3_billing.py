from screen.billing import invoice


def test_plain():
    lines = [{"cents": 1000, "qty": 2}, {"cents": 500, "qty": 1, "tax_free": True}]
    assert invoice(lines, tax_percent=10) == {"sum": 2500, "discount": 0, "tax": 200, "total": 2700}
    assert lines == [{"cents": 1000, "qty": 2}, {"cents": 500, "qty": 1, "tax_free": True}], "the lines were changed"


def test_the_minimum_itself_is_enough():
    assert invoice([{"cents": 5000, "qty": 1}], {"cents": 700, "minimum": 5000})["discount"] == 700


def test_the_discount_is_shared():
    lines = [{"cents": 3000, "qty": 1}, {"cents": 1000, "qty": 1, "tax_free": True}]
    assert invoice(lines, {"percent": 10}, tax_percent=20) == {"sum": 4000, "discount": 400, "tax": 540, "total": 4140}
