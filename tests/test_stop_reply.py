"""One learner stops a reply while the model is still writing: nobody else's page may wait for it."""

import http.client
import json
import socket
import threading
import time

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.memory import InMemorySaver

WORDS = 30


class SlowModel(BaseChatModel):
    """Writes for about six seconds, whether or not anyone is still listening."""

    @property
    def _llm_type(self):
        return "slow"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, *args, **kwargs):
        raise NotImplementedError

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        for i in range(WORDS):
            time.sleep(0.2)
            yield ChatGenerationChunk(message=AIMessageChunk(f"word{i} "))


@pytest.fixture
def port(monkeypatch, tmp_path):
    import uvicorn

    from eklavya import agent, webapp

    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    monkeypatch.setenv("EKLAVYA_VERIFY", "0")
    tutor = create_agent(SlowModel(), [], checkpointer=InMemorySaver())
    monkeypatch.setattr(agent, "build_agent", lambda *args, **kwargs: tutor)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        number = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(webapp.create_app(), port=number, log_level="error"))
    running = threading.Thread(target=server.run, daemon=True)
    running.start()
    while not server.started:
        time.sleep(0.05)
    yield number
    server.should_exit = True
    running.join(timeout=20)


def _say(port, text):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("POST", "/api/stream", json.dumps({"mode": "chat", "text": text, "thread": "stopped-chat"}),
                       {"Content-Type": "application/json"})
    return connection, connection.getresponse()


def test_stopping_a_reply_does_not_freeze_the_server(port):
    connection, reply = _say(port, "hello")
    assert "word0" in reply.readline().decode()
    reply.close()
    connection.close()   # what the Stop button does

    waits = []
    end = time.time() + 7
    while time.time() < end:
        began = time.time()
        page = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        page.request("GET", "/api/config")
        assert page.getresponse().status == 200
        waits.append(time.time() - began)
        time.sleep(0.1)
    assert max(waits) < 2, f"a page took {max(waits):.1f}s"


def test_the_chat_goes_on_after_a_stop(port):
    connection, reply = _say(port, "hello")
    reply.readline()
    reply.close()
    connection.close()

    _, reply = _say(port, "again")   # at once, while the stopped reply is still ending
    lines = [json.loads(line) for line in reply.read().splitlines()]
    assert "".join(line.get("t", "") for line in lines).split() == [f"word{i}" for i in range(WORDS)]
    assert lines[-1] == {"done": True}
