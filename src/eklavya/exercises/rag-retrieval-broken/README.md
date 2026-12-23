# The search that misses the obvious answer

A support assistant answers questions from the help centre. Since last week it often says "I don't know" although the answer is there. People also notice that one very long policy page comes up for almost everything, and that asking for three sources sometimes returns only one.

## Your job

Find and fix the bugs so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/retrieval/chunker.py`: cuts a document into overlapping chunks of words.
- `src/retrieval/index.py`: `Index`, which embeds chunks and finds the documents closest to a question.
- `fakes/embedder.py`: a fake embedding model. It counts words, so you can work out any similarity by hand.
- `demo.py`: a short run you can start with **Run file**.

## Rules the search must keep

1. A chunk has at most `size` words, and neighbouring chunks share `overlap` words, so any phrase of up to `overlap` words is whole in some chunk.
2. Similarity depends on what a text is about, not on how long it is.
3. `search(question, k)` returns the `k` best different documents (or all of them, if there are fewer), best first.
4. A document's score is the score of its best chunk.
