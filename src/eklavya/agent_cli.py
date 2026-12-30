"""Use the Claude Code or Antigravity app already signed in on this computer as the tutor's model.

Both are command-line programs that run their own tool loop, while Ekalavya (LangGraph) runs its
own. So each chat gets one running program, and Ekalavya's tools are offered to it over MCP from a
small web server on this computer:

  1. The program asks for a tool. The MCP request is left waiting, and the tool call is returned to
     LangGraph like any other model's.
  2. LangGraph runs the tool and calls the model again. The result answers the waiting request, and
     the same program carries on.

If the program for a chat is gone (restart, failover, an edited message), a new one is started and
given the conversation so far as text.

The programs sign in by themselves; nothing here reads their credentials. Their own tools, MCP
servers, hooks, memory and settings are off. For the learner's own computer only: never when hosted.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import queue
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from concurrent.futures import CancelledError, Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel, generate_from_stream
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.runnables.config import ensure_config
from langchain_core.utils.function_calling import convert_to_openai_tool

from . import config

log = logging.getLogger(__name__)

NAMES = {"claude-code": "Claude Code", "antigravity": "Antigravity"}
COMMANDS = {"claude-code": "claude", "antigravity": "agy"}

IDLE_SECONDS = 30 * 60   # a program nobody has used for this long is closed; the chat can still go on
MAX_IDLE = 4             # each program takes a few hundred MB, so only the latest chats keep theirs
SERVER_NAME = "ekalavya-tutor"   # what the program calls the server that offers it Ekalavya's tools
KEEPALIVE_SECONDS = 15   # how often a waiting tool request is told that it is still being worked on


class AgentCliError(ConnectionError):
    """The program could not answer; the message is written for the learner. It is a ConnectionError
    so that failover treats it like any other provider that is down."""


class ReplyStopped(Exception):
    """The learner stopped this reply, so nothing else should answer in its place."""


# --- finding the program ---------------------------------------------------


def find(key: str) -> str | None:
    """Where the program is installed. Both installers use ~/.local/bin, which is not always on PATH."""
    name = COMMANDS[key]
    return shutil.which(name) or shutil.which(name, path=str(Path.home() / ".local" / "bin"))


def _child_env(key: str) -> dict[str, str]:
    """The environment for the program, without API keys or settings meant for other tools: with an
    ANTHROPIC_API_KEY or GEMINI_API_KEY in sight it could bill that key instead of the subscription."""
    if key == "antigravity":
        return {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "GOOGLE_", "ANTIGRAVITY_"))}
    keep = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")  # where the login is; a subscription login
    env = {k: v for k, v in os.environ.items() if k in keep or not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    return env | {
        "ENABLE_CLAUDEAI_MCP_SERVERS": "0",               # not the connectors of their claude.ai account
        "ENABLE_TOOL_SEARCH": "false",                    # show the model every tool from the start
        "MCP_CONNECTION_NONBLOCKING": "0",                # wait for the tools before the first reply
        "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0",         # a tool may wait for the learner's yes
        "MAX_MCP_OUTPUT_TOKENS": "200000",                # Ekalavya already limits its tools' output
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_TOTAL_TOKENS_REMINDER": "off",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }


def _claude_args(binary: str) -> list[str]:
    """Claude Code reading and writing JSON lines, with its own tools and all customisation off."""
    return [binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--no-session-persistence", "--restricted", "--setting-sources", "",
            "--strict-mcp-config", "--disable-slash-commands", "--tools", ""]


_CHECK_SECONDS = 3600       # a good answer is reused for an hour
_CHECK_FAIL_SECONDS = 20    # after a problem, look again soon: they may be signing in right now
_checks: dict[str, tuple[float, list[str], str]] = {}


def check(key: str) -> tuple[list[str], str]:
    """(the models the program offers, what is wrong in plain words or ''). Uses no model quota."""
    hit = _checks.get(key)
    if hit and hit[0] > time.time():
        return hit[1], hit[2]
    models: list[str] = []
    problem = missing(key)
    if not problem:
        try:
            models, signed_in = _claude_models() if key == "claude-code" else _agy_models()
            problem = "" if signed_in else signed_out(key)
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            log.warning("could not ask %s for its models: %s", NAMES[key], exc)
            problem = f"{NAMES[key]} did not answer. Run `{COMMANDS[key]}` in a terminal to see what is wrong."
    _checks[key] = (time.time() + (_CHECK_FAIL_SECONDS if problem else _CHECK_SECONDS), models, problem)
    return models, problem


def missing(key: str) -> str:
    return "" if find(key) else f"{NAMES[key]} is not installed on this computer (no `{COMMANDS[key]}` command found)."


def signed_out(key: str) -> str:
    return f"{NAMES[key]} is not signed in. Run `{COMMANDS[key]}` in a terminal and sign in, then try again."


def _claude_models() -> tuple[list[str], bool]:
    """Claude Code lists its models and account when a session is opened, before any message."""
    hello = json.dumps({"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}})
    done = subprocess.run(_claude_args(find("claude-code")), input=hello + "\n", env=_child_env("claude-code"),
                          cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=30)
    for line in done.stdout.splitlines():
        event = json.loads(line)
        if event.get("type") == "control_response":
            reply = event["response"]["response"]
            return [m["value"] for m in reply["models"]], reply["account"].get("tokenSource") != "none"
    raise ValueError(done.stderr[-300:] or "no reply")


def _agy_models() -> tuple[list[str], bool]:
    """`agy models` prints one "id<TAB>name" line per model, or says to sign in."""
    done = subprocess.run([find("antigravity"), "models"], env=_child_env("antigravity"), stdin=subprocess.DEVNULL,
                          cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=30)
    if "sign in" in (done.stdout + done.stderr).lower():
        return [], False
    models = [line.split("\t")[0] for line in done.stdout.splitlines() if "\t" in line]
    if not models:
        raise ValueError(done.stderr[-300:] or "no models listed")
    return ["default", *models], True


# --- offering Ekalavya's tools over MCP ------------------------------------


class _McpHandler(BaseHTTPRequestHandler):
    """The few MCP requests a client makes to list and call tools. The address holds a secret made
    for one session, so nothing else on this computer can call the tools or reach another chat."""

    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        session = _by_secret.get(self.path.strip("/"))
        method, params = request.get("method"), request.get("params") or {}
        if session is None:
            self._send(404)
        elif "id" not in request:   # a notification: nothing to answer
            self._send(202)
        elif method == "initialize":
            self._reply(request, {"protocolVersion": params.get("protocolVersion"), "capabilities": {"tools": {}},
                                  "serverInfo": {"name": SERVER_NAME, "version": "1"}})
        elif method == "tools/list":
            # Claude Code saves results over 50,000 characters to a file, unless the tool says otherwise
            self._reply(request, {"tools": [{"name": t["name"], "description": t.get("description", ""),
                                             "inputSchema": t["parameters"],
                                             "_meta": {"anthropic/maxResultSizeChars": session.largest_result}}
                                            for t in session.tools]})
        elif method == "tools/call":
            self._call_tool(session, request, params)
        else:
            self._send(200, {"jsonrpc": "2.0", "id": request["id"],
                             "error": {"code": -32601, "message": f"Method not found: {method}"}})

    def do_GET(self) -> None:
        self._send(405)

    do_DELETE = do_GET

    def _call_tool(self, session: _Session, request: dict, params: dict) -> None:
        """Hold the request open until LangGraph has run the tool, which can wait on the learner."""
        waiting = session.tool_requested(params)
        token = (params.get("_meta") or {}).get("progressToken")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        ticks = 0
        try:
            while True:
                try:
                    text = waiting.result(timeout=KEEPALIVE_SECONDS)
                    break
                except TimeoutError:
                    ticks += 1
                    if token is not None:
                        self._event({"jsonrpc": "2.0", "method": "notifications/progress",
                                     "params": {"progressToken": token, "progress": ticks}})
            self._event({"jsonrpc": "2.0", "id": request["id"],
                         "result": {"content": [{"type": "text", "text": text}]}})
        except (CancelledError, OSError):
            pass  # the session was closed while the tool ran
        self.close_connection = True

    def _event(self, message: dict) -> None:
        self.wfile.write(f"event: message\ndata: {json.dumps(message)}\n\n".encode())
        self.wfile.flush()

    def _reply(self, request: dict, result: dict) -> None:
        self._send(200, {"jsonrpc": "2.0", "id": request["id"], "result": result})

    def _send(self, status: int, body: dict | None = None) -> None:
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:
        pass


_lock = threading.Lock()
_server: ThreadingHTTPServer | None = None
_by_secret: dict[str, _Session] = {}                  # every open session
_idle: OrderedDict[str, _Session] = OrderedDict()     # id of its last reply -> a session waiting to go on


def _server_port() -> int:
    global _server
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(("127.0.0.1", 0), _McpHandler)
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, daemon=True).start()
        return _server.server_address[1]


# --- one running program ---------------------------------------------------


class _Session:
    """One running program holding one conversation. The two subclasses speak each program's protocol."""

    key: str
    longest_tool = IDLE_SECONDS   # how long the program waits for a tool before giving up on it
    largest_result = 500_000      # the bytes of a tool result it shows the model in full

    def __init__(self, model: str, system: str, tools: list[dict], quick: bool, timeout: float) -> None:
        self.model, self.system, self.tools, self.quick, self.timeout = model, system, tools, quick, timeout
        self.secret = uuid.uuid4().hex
        self.events: queue.Queue = queue.Queue()
        self.calls: dict[str, Future] = {}      # tool call id -> its result, once there is one
        self.open_calls: set[str] = set()       # the calls LangGraph is running now
        self.seen = ""                          # fingerprint of the messages before the last reply
        self.reply_id = _current_reply()        # the reply it is working on
        self.stopped_by_learner = False
        self.closed = False
        self.timer: threading.Timer | None = None
        self.folder = Path(tempfile.mkdtemp(prefix="ekalavya-"))   # private to this user account
        _by_secret[self.secret] = self
        try:
            self.url = f"http://127.0.0.1:{_server_port()}/{self.secret}"
            with open(self.folder / "errors.log", "w") as errors:
                self.process = subprocess.Popen(
                    self.command(), cwd=self.folder, env=_child_env(self.key), stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=errors, encoding="utf-8", errors="replace",
                    start_new_session=True)     # its own group, so its helpers are stopped with it
            threading.Thread(target=self._read, daemon=True).start()
            self.start()
        except BaseException:
            self.close()
            raise

    # what each program does its own way

    def command(self) -> list[str]:
        raise NotImplementedError

    def start(self) -> None:
        """Anything to say before the first message."""

    def ask(self, text: str) -> None:
        raise NotImplementedError

    def reply(self) -> Iterator[AIMessageChunk]:
        """Stream one reply, up to the end of the turn or the tools it asks for (see open_calls)."""
        raise NotImplementedError

    def tool_requested(self, params: dict) -> Future:
        raise NotImplementedError

    # shared

    def result_of(self, call_id: str) -> Future:
        """The result of a tool call, waited for by the MCP request. Either side may come first."""
        return self.calls.setdefault(call_id, Future())

    def send(self, message: dict) -> None:
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise self.stopped() from None

    def _read(self) -> None:
        for line in self.process.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                pass  # a stray line that is not part of the protocol
        self.events.put(None)

    def next_event(self) -> dict:
        try:
            event = self.events.get(timeout=self.timeout)
        except queue.Empty:
            raise AgentCliError(f"{NAMES[self.key]} stopped answering. Send your message again.") from None
        if event is None:
            raise self.stopped()
        return event

    def stopped(self) -> Exception:
        if self.stopped_by_learner:
            return ReplyStopped()
        try:
            log.warning("%s stopped: %s", NAMES[self.key], (self.folder / "errors.log").read_text()[-2000:])
        except OSError:
            pass
        return AgentCliError(f"{NAMES[self.key]} stopped unexpectedly. Send your message again.")

    def close(self) -> None:
        with _lock:
            if self.closed:
                return
            self.closed = True
            _by_secret.pop(self.secret, None)
        if self.timer:
            self.timer.cancel()
        for result in list(self.calls.values()):
            result.cancel()
        process = getattr(self, "process", None)
        if process:
            _stop(process)
        shutil.rmtree(self.folder, ignore_errors=True)


def _stop(process: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
            process.wait(timeout=2)
        except (ProcessLookupError, PermissionError):   # already gone (macOS says "not permitted")
            break
        except subprocess.TimeoutExpired:
            pass
    process.poll()


class _ClaudeSession(_Session):
    """Claude Code with JSON lines in and out:
    https://code.claude.com/docs/en/headless and https://code.claude.com/docs/en/cli-reference"""

    key = "claude-code"

    def command(self) -> list[str]:
        (self.folder / "system.md").write_text(self.system or "You are a helpful assistant.")
        servers = {SERVER_NAME: {"type": "http", "url": self.url, "alwaysLoad": True}} if self.tools else {}
        (self.folder / "mcp.json").write_text(json.dumps({"mcpServers": servers}))
        return [*_claude_args(find(self.key)), "--model", self.model, *(["--effort", "low"] if self.quick else []),
                "--system-prompt-file", str(self.folder / "system.md"), "--mcp-config", str(self.folder / "mcp.json"),
                "--permission-mode", "dontAsk", "--allowedTools", f"mcp__{SERVER_NAME}"]

    def ask(self, text: str) -> None:
        self.send({"type": "user", "message": {"role": "user", "content": text}})

    def tool_requested(self, params: dict) -> Future:
        return self.result_of(params["_meta"]["claudecode/toolUseId"])

    def reply(self) -> Iterator[AIMessageChunk]:
        prefix = f"mcp__{SERVER_NAME}__"
        while True:
            event = self.next_event()
            if event["type"] == "result":
                if event.get("is_error"):
                    raise AgentCliError(self.failure(str(event.get("result") or event.get("errors") or "")))
                return
            if event["type"] != "stream_event":
                continue
            event = event["event"]
            if event["type"] == "content_block_start" and event["content_block"]["type"] == "tool_use":
                block = event["content_block"]
                self.open_calls.add(block["id"])
                yield AIMessageChunk("", tool_call_chunks=[tool_call_chunk(
                    name=block["name"].removeprefix(prefix), args="", id=block["id"], index=event["index"])])
            elif event["type"] == "content_block_delta" and event["delta"]["type"] == "text_delta":
                yield AIMessageChunk(event["delta"]["text"])
            elif event["type"] == "content_block_delta" and event["delta"]["type"] == "input_json_delta":
                yield AIMessageChunk("", tool_call_chunks=[tool_call_chunk(
                    args=event["delta"]["partial_json"], index=event["index"])])
            elif event["type"] == "message_delta" and event.get("usage"):
                used = event["usage"]
                read, wrote = used.get("cache_read_input_tokens") or 0, used.get("cache_creation_input_tokens") or 0
                yield _usage(used.get("input_tokens") or 0, used.get("output_tokens") or 0, read, wrote)
            elif event["type"] == "message_stop" and self.open_calls:
                return

    def failure(self, text: str) -> str:
        return signed_out(self.key) if "/login" in text else f"Claude Code could not answer: {text[:300]}"


class _AgySession(_Session):
    """Antigravity over the Agent Client Protocol (`agy acp`): https://agentclientprotocol.com"""

    key = "antigravity"
    # It gives up on a tool after 3 minutes, and cuts the middle out of results over about 10,000
    # bytes, with no setting for either. Past these limits a new one is started from the history.
    longest_tool = 170
    largest_result = 9_000
    AGENT = "ekalavya"

    def command(self) -> list[str]:
        # An agent of our own, in this session's folder: our instructions in place of agy's, none of
        # its tools, and none of the learner's rules, skills or MCP servers.
        agent = self.folder / ".agents" / "agents" / self.AGENT / "agent.md"
        agent.parent.mkdir(parents=True)
        about = {"name": self.AGENT, "description": "Ekalavya", "mainAgent": True, "subagent": False,
                 "inheritCustomizations": False, "excludeDefaultComponents": True, "tools": []}
        agent.write_text(f"---\n{json.dumps(about)}\n---\n\n{self.system or 'You are a helpful assistant.'}\n")
        return [find(self.key), "acp", "--add-dir", str(self.folder), "--agent", self.AGENT]

    def start(self) -> None:
        self.last_id = 0
        self.conversation = ""
        self.request("initialize", {"protocolVersion": 1, "clientCapabilities": {},
                                    "clientInfo": {"name": "ekalavya", "version": "1"}})
        servers = [{"type": "http", "name": SERVER_NAME, "url": self.url, "headers": []}] if self.tools else []
        opened = self.request("session/new", {"cwd": str(self.folder), "mcpServers": servers,
                                              "_meta": {"antigravity": {"eagerMcpServers": [SERVER_NAME]}}})
        self.conversation = opened["sessionId"]
        if self.model != "default":
            self.request("session/set_model", {"sessionId": self.conversation, "modelId": self.model})

    def post(self, method: str, params: dict) -> int:
        self.last_id += 1
        self.send({"jsonrpc": "2.0", "id": self.last_id, "method": method, "params": params})
        return self.last_id

    def request(self, method: str, params: dict) -> dict:
        wanted = self.post(method, params)
        while True:
            event = self.next_event()
            if event.get("id") == wanted and "method" not in event:
                return self.answer(event)

    def answer(self, event: dict) -> dict:
        if "error" in event:
            text = str(event["error"].get("message") or event["error"])
            signed_in = "sign in" not in text.lower() and "auth" not in text.lower()
            raise AgentCliError(f"Antigravity could not answer: {text[:300]}" if signed_in else signed_out(self.key))
        return event["result"]

    def ask(self, text: str) -> None:
        self.turn = self.post("session/prompt", {"sessionId": self.conversation,
                                                 "prompt": [{"type": "text", "text": text}]})

    def tool_requested(self, params: dict) -> Future:
        call_id = f"call_{uuid.uuid4().hex}"
        waiting = self.result_of(call_id)
        self.events.put({"tool_call": tool_call_chunk(
            name=params["name"], args=json.dumps(params.get("arguments") or {}), id=call_id)})
        return waiting

    def reply(self) -> Iterator[AIMessageChunk]:
        while True:
            event = self.next_event()
            if "tool_call" in event:
                call = event["tool_call"]
                self.open_calls.add(call["id"])
                yield AIMessageChunk("", tool_call_chunks=[{**call, "index": 0}])
                return
            if event.get("method") == "session/request_permission":
                allow = [o["optionId"] for o in event["params"]["options"] if o["kind"] == "allow_once"]
                self.send({"jsonrpc": "2.0", "id": event["id"], "result": {"outcome": (
                    {"outcome": "selected", "optionId": allow[0]} if allow else {"outcome": "cancelled"})}})
            elif event.get("method") == "session/update":
                update = event["params"]["update"]
                if update["sessionUpdate"] == "agent_message_chunk" and update["content"]["type"] == "text":
                    yield AIMessageChunk(update["content"]["text"])
            elif event.get("id") == self.turn:
                used = self.answer(event).get("usage") or {}
                yield _usage(used.get("inputTokens") or 0, used.get("outputTokens") or 0,
                             used.get("cachedReadTokens") or 0, used.get("cachedWriteTokens") or 0)
                return

    def close(self) -> None:
        already = self.closed
        super().close()
        if not already and getattr(self, "conversation", ""):   # agy saves every conversation: remove ours
            subprocess.Popen([find(self.key), "conversations", "clean", "--yes", self.conversation],
                             env=_child_env(self.key), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)


SESSIONS = {"claude-code": _ClaudeSession, "antigravity": _AgySession}


def _usage(fresh: int, output: int, cache_read: int, cache_write: int) -> AIMessageChunk:
    total_in = fresh + cache_read + cache_write
    return AIMessageChunk("", usage_metadata={
        "input_tokens": total_in, "output_tokens": output, "total_tokens": total_in + output,
        "input_token_details": {"cache_read": cache_read, "cache_creation": cache_write}})


def for_one_reply(run_config: dict) -> dict:
    """The same LangGraph config with a mark of its own, so that `stop` ends this reply and never the
    next one in the same chat, which may have begun already."""
    return {**run_config, "configurable": {**run_config.get("configurable", {}), "__reply": uuid.uuid4().hex}}


def _current_reply() -> str | None:
    return (ensure_config().get("configurable") or {}).get("__reply")


def stop(run_config: dict) -> None:
    """The learner stopped this reply: end it now rather than let it use up their plan."""
    for session in list(_by_secret.values()):
        if session.reply_id == run_config["configurable"]["__reply"]:
            session.stopped_by_learner = True
            session.close()


def close_all() -> None:
    _idle.clear()
    for session in list(_by_secret.values()):
        session.close()


atexit.register(close_all)


# --- the chat model --------------------------------------------------------


def _text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return "".join(b if isinstance(b, str) else b.get("text", "") for b in message.content)


def _fingerprint(messages: list[BaseMessage]) -> str:
    parts = [(m.type, _text(m), [c["id"] for c in getattr(m, "tool_calls", [])]) for m in messages]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _transcript(messages: list[BaseMessage]) -> str:
    """The conversation as one message, for a program that was not there for it."""
    if len(messages) == 1:
        return _text(messages[0])
    parts = []
    for m in messages:
        if m.type == "tool":
            parts.append(f"<tool_result name={json.dumps(m.name or '')}>\n{_text(m)}\n</tool_result>")
            continue
        if text := _text(m):
            who = "you" if m.type == "ai" else "learner"
            parts.append(f"<{who}>\n{text}\n</{who}>")
        parts += [f"<tool_call name={json.dumps(c['name'])}>{json.dumps(c['args'])}</tool_call>"
                  for c in getattr(m, "tool_calls", [])]
    return ("This conversation is already under way. Everything so far, oldest first:\n\n<conversation>\n"
            + "\n".join(parts) + "\n</conversation>\n\nContinue it with your next reply to the last entry. The tool calls "
            "above have been made already; if you need another tool, call it for real rather than writing it "
            "out. Do not mention this note.")


class AgentCliModel(BaseChatModel):
    """Claude Code or Antigravity as a LangChain chat model."""

    key: str
    model: str = "default"
    quick: bool = False
    timeout: float = 150
    tools: list[dict[str, Any]] = []

    @property
    def _llm_type(self) -> str:
        return self.key

    def bind_tools(self, tools, **kwargs):  # type: ignore[override]
        return self.model_copy(update={"tools": [convert_to_openai_tool(t)["function"] for t in tools]})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return generate_from_stream(self._stream(messages, stop, run_manager, **kwargs))

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        session = self._waiting_session(messages) or self._new_session(messages)
        session.reply_id = _current_reply()
        reply_id = f"{self.key}-{uuid.uuid4().hex}"
        finished = False
        try:
            for chunk in session.reply():
                chunk.id = reply_id
                yield ChatGenerationChunk(message=chunk)
            finished = True
        finally:   # also reached when the learner stops the reply
            if finished and self.tools:
                session.seen = _fingerprint(messages)
                _keep(reply_id, session)
            else:
                session.close()

    def _waiting_session(self, messages: list[BaseMessage]) -> _Session | None:
        """The program that gave the last reply, handed the new messages, if it can simply go on."""
        last = max((i for i, m in enumerate(messages) if m.type == "ai"), default=None)
        if last is None:
            return None
        with _lock:
            session = _idle.pop(messages[last].id, None)
        if session is None:
            return None
        session.timer.cancel()
        new = messages[last + 1:]
        same = (session.process.poll() is None and session.model == self.model and session.tools == self.tools
                and session.seen == _fingerprint(messages[:last]))
        if (same and session.open_calls and {getattr(m, "tool_call_id", None) for m in new} == session.open_calls
                and all(len(_text(m).encode()) <= session.largest_result for m in new)):
            session.open_calls = set()
            for m in new:
                session.result_of(m.tool_call_id).set_result(_text(m))
            return session
        if same and not session.open_calls and new and all(m.type == "human" for m in new):
            session.ask("\n\n".join(_text(m) for m in new))
            return session
        log.info("%s: cannot go on with the running program, starting again from the history", NAMES[self.key])
        session.close()
        return None

    def _new_session(self, messages: list[BaseMessage]) -> _Session:
        if config.DEPLOYED:
            raise AgentCliError(f"{NAMES[self.key]} works only when Ekalavya runs on your own computer.")
        if problem := missing(self.key):
            raise AgentCliError(problem)
        system = "\n\n".join(_text(m) for m in messages if m.type == "system")
        session = SESSIONS[self.key](self.model, system, self.tools, self.quick, self.timeout)
        try:
            session.ask(_transcript([m for m in messages if m.type != "system"]))
        except AgentCliError:
            session.close()
            raise
        return session


def _keep(reply_id: str, session: _Session) -> None:
    """Leave the program running for the chat's next message, closing the ones used longest ago."""
    session.timer = threading.Timer(session.longest_tool if session.open_calls else IDLE_SECONDS, _expire, [reply_id])
    session.timer.daemon = True
    session.timer.start()
    with _lock:
        _idle[reply_id] = session
        extra = [_idle.popitem(last=False)[1] for _ in range(len(_idle) - MAX_IDLE)]
    for old in extra:
        old.close()


def _expire(reply_id: str) -> None:
    with _lock:
        session = _idle.pop(reply_id, None)
    if session:
        session.close()
