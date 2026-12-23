# A work queue that loses nothing

Workers take jobs from a queue. Workers crash, hang, and sometimes come back from the dead to report on a job somebody else has finished. The interview version comes in parts, each extending your code, and most people run out of time in part 3.

## Your job

Write `WorkQueue` in `src/workqueue/queue.py`, part by part: `tests/test_1_basics.py`, then `test_2_failures.py`, then `test_3_dependencies.py`. Run the tests with **Run tests**.

## The queue

Every call that needs the time gets `now`, a number that never goes down.

**Part 1.** `add(job)` puts a job (a text, unique) at the end. `reserve(now)` hands out the first ready job as `(job, receipt)`, or `None`. The receipt is a new text every time. `complete(receipt, now)` finishes the job and returns `True`. A finished job is never handed out again.

**Part 2.** A reservation lasts `visibility` seconds, up to but not including `now + visibility`. After that the job is ready again and its old receipt is worthless: `complete` and `fail` return `False` and change nothing. `fail(receipt, now)` gives the job back at once and returns `True`. A job that comes back, either way, goes to the end of the queue. If its reservation number `max_tries` ends without success, it goes to `dead` instead, a list in the order they died. When several reservations run out before a call, they come back in the order they ran out.

**Part 3.** `add(job, after=[...])` names jobs that must be completed first; they may be unknown until later. A job becomes ready, at the end of the queue, when the last of them completes. When a job dies, every job waiting for it, directly or not, dies too, right after it, in the order they were added. `add` raises `ValueError` for a job that exists, and for one that would wait for itself, directly or in a circle; then nothing is added.
