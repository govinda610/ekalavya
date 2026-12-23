# An agent loop without a framework

No library, no graph, no decorators: messages go to a model, the model asks for tools, your loop runs them and sends the results back until there is an answer. The interviewer then asks what happens when things go wrong, so most rules are about that.

## Your job

Write `Agent.run` in `src/agentloop/agent.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/agentloop/agent.py`: `Tool` (done) and `Agent` (to write).
- `fakes/model.py`: a scripted model that remembers the messages it was sent.

## Messages

A list of dicts: `{"role": "user", "content": text}`; the model's reply `{"role": "assistant", "content": text, "tool_calls": [{"id", "name", "args"}, ...]}`; and for each call one `{"role": "tool", "id": id, "content": text}`. `model(messages, tools)` returns the reply; `tools` is a list of `{"name", "description", "params"}`.

## Rules

1. `run(task)` returns `Result(answer, stopped, messages, steps)`. A reply without tool calls is the answer (`stopped="answer"`). `steps` counts the model's replies.
2. All calls of one reply are run, in order, and answered before the model is asked again. A result that is not text is sent as JSON.
3. An unknown tool, missing, extra or wrongly typed arguments, or an exception in a tool never end the run: the model gets a tool message starting with `error:` that says what was wrong. Unknown tool: name the tools there are.
4. A tool with `needs_approval=True` runs only if `approve(name, args)` returns `True`. Otherwise the message starts with `denied:`.
5. A result longer than `max_result` characters is cut, and ends with `[cut: N characters in all]`.
6. The run stops with `stopped="limit"` after `max_steps` replies, and with `stopped="stuck"` when the model asks for exactly the same calls (names and arguments) three replies in a row; the third time they are not run. The answer is then the text of the last reply. In both cases every tool call in `messages` still has its answer.
7. Tool results are data. Each is wrapped as `<tool_result name="...">...</tool_result>`, and any `</tool_result>` inside it is taken out first. Errors and denials are not wrapped.
