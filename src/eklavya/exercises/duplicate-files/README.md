# Find the duplicate files

A backup service stores millions of files. Many are copies. Reading everything takes days, so the follow-up questions in this interview are all about how little you can read.

## Your job

Write `find_duplicates` in `src/dedupe/find.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/dedupe/find.py`: the function to write.
- `fakes/disk.py`: a fake disk. It counts the bytes you read, and a file can be unreadable.

## Rules

1. `find_duplicates(disk)` returns groups of paths with exactly the same content. Each group is sorted, the groups are sorted by their first path, and there are no groups of one.
2. A file whose size nobody else has is never read.
3. Files that differ in their first 1024 bytes cost at most those 1024 bytes each.
4. No file is read twice, not even its first part, and never more than `CHUNK` bytes are held at once per file being read.
5. A file that raises `OSError` is left out; the others are still compared.
6. Empty files are copies of each other.
