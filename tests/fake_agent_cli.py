"""A stand-in for the `claude` and `agy` programs (test_agent_cli.py links it under both names).

What it does depends on words in the message: FAKE_TOOLS asks for two tools and repeats their results,
FAKE_SLOW never finishes, FAKE_DIE exits, FAKE_SEES tells what it was started with. Anything else is echoed with
the number of messages this process has had, so a test can tell a running program from a new one.
"""

import json
import os
import sys
import time
import urllib.request

name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
turn = 0


def out(message):
    print(json.dumps(message), flush=True)


def flag(option):
    return args[args.index(option) + 1]


def mcp(url, method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"})) as reply:
        text = reply.read().decode()
    return json.loads(text.split("data: ")[-1])["result"]


def answer(text, url, say, call_tools):
    global turn
    turn += 1
    if "FAKE_DIE" in text:
        sys.exit(1)
    if "FAKE_SLOW" in text:
        while True:
            say("tick ")
            time.sleep(0.05)
    if "FAKE_SEES" in text:
        say(json.dumps({"args": args, "env": sorted(os.environ), "cwd": os.getcwd(),
                        "tools": [t["name"] for t in mcp(url, "tools/list", {})["tools"]] if url else []}))
    elif "FAKE_TOOLS" in text and "<tool_result" not in text:
        say("Let me look. ")
        say("Results: " + " | ".join(call_tools([("look_up", {"word": "a"}), ("look_up", {"word": "b"})])))
    else:
        say(f"{turn}: {text}")


def claude():
    url = None
    if "--mcp-config" in args:
        servers = json.load(open(flag("--mcp-config")))["mcpServers"]
        url = servers["ekalavya-tutor"]["url"] if servers else None

    def event(e):
        out({"type": "stream_event", "event": e})

    def say(text):
        event({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}})

    def call_tools(calls):
        for i, (tool, tool_args) in enumerate(calls):
            event({"type": "content_block_start", "index": i + 1, "content_block": {
                "type": "tool_use", "id": f"toolu_{i}", "name": f"mcp__ekalavya-tutor__{tool}"}})
            event({"type": "content_block_delta", "index": i + 1, "delta": {
                "type": "input_json_delta", "partial_json": json.dumps(tool_args)}})
        event({"type": "message_delta", "usage": {"input_tokens": 1, "cache_read_input_tokens": 9, "output_tokens": 2}})
        event({"type": "message_stop"})
        return [mcp(url, "tools/call", {"name": tool, "arguments": a, "_meta": {"claudecode/toolUseId": f"toolu_{i}"}})
                ["content"][0]["text"] for i, (tool, a) in enumerate(calls)]

    for line in sys.stdin:
        message = json.loads(line)
        if message["type"] == "control_request":
            source = {"tokenSource": "none"} if os.environ.get("FAKE_SIGNED_OUT") else {}
            out({"type": "control_response", "response": {"response": {
                "models": [{"value": "default"}, {"value": "haiku"}], "account": source}}})
        elif os.environ.get("FAKE_SIGNED_OUT"):
            out({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"})
        else:
            answer(message["message"]["content"], url, say, call_tools)
            event({"type": "message_stop"})
            out({"type": "result", "is_error": False, "result": ""})


def agy():
    if args[0] == "models":
        if os.environ.get("FAKE_SIGNED_OUT"):
            sys.exit("Error: Please sign in to view available models.")
        print("Fetching available models...\ngemini-x-low\tGemini X (Low)")
        return
    if args[0] == "conversations":
        with open(os.environ["FAKE_LOG"], "a") as log:
            log.write(" ".join(args) + "\n")
        return
    url = None

    def say(text):
        out({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})

    def call_tools(calls):
        return [mcp(url, "tools/call", {"name": tool, "arguments": a})["content"][0]["text"] for tool, a in calls]

    for line in sys.stdin:
        message = json.loads(line)
        params, result = message.get("params"), {}
        if message["method"] == "session/new":
            if os.environ.get("FAKE_SIGNED_OUT"):
                out({"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": "Authentication required"}})
                continue
            url = params["mcpServers"][0]["url"] if params["mcpServers"] else None
            result = {"sessionId": "s1"}
        elif message["method"] == "session/prompt":
            answer(params["prompt"][0]["text"], url, say, call_tools)
            result = {"stopReason": "end_turn", "usage": {"inputTokens": 1, "cachedReadTokens": 9, "outputTokens": 2}}
        out({"jsonrpc": "2.0", "id": message["id"], "result": result})


claude() if name == "claude" else agy()
