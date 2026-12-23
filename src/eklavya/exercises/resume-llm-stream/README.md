# The answer that repeats itself

A chat app shows a model's answer as it is written. On trains and in lifts the connection drops. The app reconnects, and the user sees half a sentence twice, or the answer simply stops in the middle.

## Your job

Write `stream_answer` in `src/streamclient/client.py`, and the small parser it uses, so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/streamclient/client.py`: `parse_events` and `stream_answer`, both to write.
- `fakes/server.py`: a fake server that sends server-sent events and drops the connection where the test tells it to.

## The protocol

The server sends text pieces that together form events. An event is some `field: value` lines followed by an empty line, for example `id: 7`, `event: token`, `data: "Hel"`. A line that starts with `:` is a keep-alive and means nothing. The value of `data` is JSON. A piece can end anywhere, even in the middle of a word.

Event kinds: `token` (data is a string to show), `done` (the answer is complete), `error` (data is a message; the answer failed for good). A `token` always has an `id`, a whole number that goes up by one.

`server.connect(last_id)` returns an iterator of text pieces starting after event `last_id` (`None` means from the beginning). After a reconnect the server may repeat a few events you already have. A drop raises `ConnectionError`; the iterator may also just end early.

## Rules

1. `stream_answer` yields every token exactly once and in order, whatever drops or repeats.
2. An event cut off by a drop does not count; it is received again after reconnecting.
3. After a drop it reconnects from the last complete event. It gives up with `ConnectionError` after `max_retries` reconnects in a row that brought no new token. A new token resets the count.
4. Before each reconnect it calls `sleep(delay)`: 1, 2, 4 ... seconds, starting at 1 again after progress.
5. On `error` it raises `AnswerFailed` with the message and does not reconnect.
