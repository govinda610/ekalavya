# An iterator that can be saved

A training job reads batches for weeks. When the machine fails it must continue with exactly the batch that would have come next: no example twice, none skipped. A Python generator cannot be saved, so you write the iterator yourself.

## Your job

Write `Stream` in `src/loader/stream.py`, part by part. Run the tests with **Run tests**.

## Rules

1. `Stream(data, batch, seed=None, epochs=1)` is an iterator over lists of `batch` examples. An epoch goes through all of `data` once; its last batch may be shorter. `epochs=None` never ends. `iter(stream)` is the stream itself.
2. With a `seed`, every epoch has its own random order, always the same for the same seed and epoch. Without one, the order is that of `data`.
3. `state()` returns a small dict that survives `json.dumps`, no larger for more data. `restore(state)` makes any stream over the same data continue there, forwards or backwards. A state taken with other settings (`batch`, `seed`, length of the data) raises `ValueError` and changes nothing.
4. `split(rank, world)` returns a new stream over the same order for one of `world` machines: machine `rank` gets batches `rank`, `rank + world`, ... of each epoch, so that together they see everything once. It has its own state.
5. Changing a batch that was handed out, or the list `data`'s order later, is the caller's problem; but `Stream` itself never changes `data`.
