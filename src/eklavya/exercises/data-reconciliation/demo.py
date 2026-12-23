"""Run this file to compare two small ledgers."""

from ledger.reconcile import Entry, reconcile

shop = [Entry("s1", 1, 500, "INV-1"), Entry("s2", 2, 700, "INV-2"), Entry("s3", 2, 300)]
bank = [Entry("b1", 2, 500, "INV-1"), Entry("b2", 4, 700), Entry("b3", 2, 999)]
print(reconcile(shop, bank))
