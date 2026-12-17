"""The tutor sees the whole chat: no message window. A chat is only compacted (by deepagents'
SummarizationMiddleware) once it nears the context budget, ~255K tokens."""

import gc
import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-hist-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from eklavya import agent as ag  # noqa: E402


def _summarizers():
    from deepagents.middleware.summarization import SummarizationMiddleware
    return [o for o in gc.get_objects() if isinstance(o, SummarizationMiddleware)]


def test_no_message_window_and_compaction_only_near_the_budget():
    from langchain_core.messages import AIMessage, HumanMessage

    before = set(map(id, _summarizers()))
    ag.build_agent("test prompt", [], checkpointer=InMemorySaver())
    new = [m for m in _summarizers() if id(m) not in before]
    assert new, "the tutor agent has no summarization middleware"
    assert not hasattr(ag, "_HISTORY_MAX_MESSAGES")
    mw = new[0]
    assert mw.model.profile["max_input_tokens"] == ag._CONTEXT_BUDGET_TOKENS == 300_000

    # 200 messages of a normal chat: far below the budget, so nothing is compacted.
    chat = [HumanMessage(content=f"question {i} " * 20) if i % 2 == 0
            else AIMessage(content=f"answer {i} " * 60) for i in range(200)]
    assert not mw._should_summarize(chat, mw.token_counter(chat))
    # ~260K tokens: past 85% of the budget, so it compacts.
    huge = [HumanMessage(content="x " * 4000) for _ in range(140)]
    assert mw._should_summarize(huge, mw.token_counter(huge))
