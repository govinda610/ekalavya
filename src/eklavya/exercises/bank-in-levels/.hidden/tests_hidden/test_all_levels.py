from bank.bank import Bank


def test_payments_due_in_order_with_history_at_their_own_time():
    b = Bank()
    b.create(1, "a"); b.deposit(1, "a", 100)
    b.schedule(2, "a", 70, 8); b.schedule(3, "a", 40, 3)     # due 10 and 6
    assert b.balance_at(50, "a", 6) == 60 and b.balance_at(50, "a", 10) == 60
    assert b.top_spenders(51, 1) == ["a(40)"]


def test_a_payment_of_a_merged_account_uses_the_new_balance():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "a", 100)
    b.schedule(2, "b", 60, 5)
    b.merge(3, "a", "b")
    assert b.deposit(7, "a", 1) == 41


def test_payment_due_at_the_moment_of_the_merge_belongs_to_the_old_account():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "a", 100)
    b.schedule(1, "b", 60, 4)
    b.merge(5, "a", "b")                     # b had no money at 5, so it was skipped
    assert b.deposit(6, "a", 1) == 101


def test_a_name_can_be_used_again_after_a_merge():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "b", 9)
    b.merge(2, "a", "b")
    assert b.create(3, "b") and b.balance_at(4, "b", 3) == 0 and b.balance_at(4, "b", 2) is None


def test_receiving_money_is_not_spending():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "a", 5); b.transfer(2, "a", "b", 5)
    assert b.top_spenders(3, 2) == ["a(5)", "b(0)"]
