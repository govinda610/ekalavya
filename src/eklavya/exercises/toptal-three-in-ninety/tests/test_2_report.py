import sqlite3

import pytest

from screen.report import TOP_CUSTOMERS


def ask(customers, orders):
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE customers(id INTEGER, name TEXT, country TEXT);"
                     "CREATE TABLE orders(id INTEGER, customer_id INTEGER, day TEXT, cents INTEGER, status TEXT);")
    db.executemany("INSERT INTO customers VALUES(?,?,?)", customers)
    db.executemany("INSERT INTO orders VALUES(?,?,?,?,?)", [(i, *o) for i, o in enumerate(orders)])
    return db.execute(TOP_CUSTOMERS).fetchall()


PEOPLE = [(1, "Ada", "UK"), (2, "Bo", "UK"), (3, "Cy", "IN")]


@pytest.mark.concept("Databases: SQL deep dive, indexing, transactions, PostgreSQL")
def test_best_per_month_and_country():
    assert ask(PEOPLE, [(1, "2026-01-03", 500, "paid"), (1, "2026-01-20", 200, "paid"), (2, "2026-01-05", 600, "paid"),
                        (3, "2026-01-09", 50, "paid"), (2, "2026-02-01", 10, "paid"), (1, "2026-02-02", 999, "refunded")]) == [
        ("2026-01", "IN", "Cy", 50), ("2026-01", "UK", "Ada", 700), ("2026-02", "UK", "Bo", 10)]


def test_ties_are_all_shown():
    assert ask(PEOPLE, [(2, "2026-01-01", 5, "paid"), (1, "2026-01-02", 5, "paid")]) == [
        ("2026-01", "UK", "Ada", 5), ("2026-01", "UK", "Bo", 5)]
