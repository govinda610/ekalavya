"""A model called INSIDE a tool (the rubric judge) must not stream into the tutor's reply."""
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel, GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from eklavya.agent import nested_model_output

JUDGE = GenericFakeChatModel(messages=iter([AIMessage(content='{"criteria": [{"id": "loss"}]}')]))


@tool
def grade_rubric(answer: str) -> str:
    """Grade an answer with a separate judge model."""
    return JUDGE.invoke(answer).content


class _ToolCallingFake(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kw):
        return self


def test_judge_tokens_inside_a_tool_are_filtered_out():
    tutor = _ToolCallingFake(responses=[
        AIMessage(content="", tool_calls=[{"name": "grade_rubric", "args": {"answer": "x"}, "id": "c1"}]),
        AIMessage(content="Both graded."),
    ])
    agent = create_agent(tutor, tools=[grade_rubric])
    shown, raw = [], []
    for chunk, meta in agent.stream({"messages": [("user", "hi")]}, stream_mode="messages"):
        if getattr(chunk, "type", "") == "tool":
            continue
        raw.append(str(chunk.content))
        if not nested_model_output(chunk, meta):
            shown.append(str(chunk.content))
    assert "criteria" in "".join(raw)          # the leak is real without the filter
    assert "criteria" not in "".join(shown)    # and gone with it
    assert "Both graded." in "".join(shown)
