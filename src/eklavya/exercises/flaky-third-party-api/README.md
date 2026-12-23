# Half the batch worked

Every night you push contacts to a customer's CRM, up to 5 at a time. The CRM is unreliable: it may save some contacts of a batch and refuse others, ask you to slow down, or not answer at all. Today's script raises on the first problem, loses track of what was saved, and starts again from zero.

## Your job

Write `push_contacts` in `src/crmsync/sync.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/crmsync/sync.py`: the function to write, the errors the client raises, and the `Report` you return.
- `fakes/crm.py`: a fake CRM. A test scripts how it answers; it keeps what was really saved, and a clock that never waits.

## The CRM's behaviour

`crm.save(batch)` takes a list of contacts (at most 5) and returns one status per contact, in the same order: `"saved"`, `"invalid"` (never going to work) or `"busy"` (try again later). It can also raise `RateLimited(retry_after)` (nothing was saved) or `NoAnswer` (some, all or none may have been saved). Saving a contact whose `id` was saved before changes nothing and says `"saved"`.

## Rules

1. Every contact ends up in exactly one list of the report: `saved`, `invalid` or `gave_up`, as ids, each list in input order.
2. Only contacts that are not settled yet are sent again. An `"invalid"` contact is never sent twice.
3. Contacts are sent in rounds: all the unsettled ones, in input order, in batches of 5. There are at most `rounds` rounds; what is still unsettled then goes to `gave_up`.
4. After `RateLimited(retry_after)` wait exactly that long with `clock.sleep`, then send the same batch again. This does not use up a round.
5. Between rounds wait 1, 2, 4 ... seconds. No waiting after the last round, or when nothing is left.
6. One failing batch does not stop the other batches of the round.
