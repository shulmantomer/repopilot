import io
import json

import pytest

from repopilot.mcp_server import SUPPORTED_VERSIONS, Server, ToolError, serve


class EchoTools:
    """A toolbox with one tool, for testing the protocol alone."""

    instructions = "Test instructions."

    def definitions(self):
        return [
            {
                "name": "echo",
                "description": "Echo the text back.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            }
        ]

    def call(self, name, arguments):
        if name != "echo":
            raise KeyError(name)
        if "text" not in arguments:
            raise ToolError("echo needs 'text'")
        if arguments["text"] == "boom":
            raise RuntimeError("an unexpected failure")
        return arguments["text"]


def request(method, params=None, message_id=1):
    message = {"jsonrpc": "2.0", "id": message_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


@pytest.fixture
def server():
    return Server(EchoTools())


def test_initialize_echoes_a_supported_version(server):
    reply = server.handle(request("initialize", {"protocolVersion": "2025-06-18"}))

    result = reply["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["capabilities"] == {"tools": {}}
    assert result["serverInfo"]["name"] == "repo-knowledge"
    assert result["instructions"] == "Test instructions."


def test_initialize_answers_an_unknown_version_with_the_latest_supported(server):
    reply = server.handle(request("initialize", {"protocolVersion": "2099-01-01"}))

    assert reply["result"]["protocolVersion"] == SUPPORTED_VERSIONS[0] == "2025-11-25"


def test_notifications_get_no_reply(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_ping_gets_an_empty_result(server):
    assert server.handle(request("ping", message_id=7)) == {"jsonrpc": "2.0", "id": 7, "result": {}}


def test_tools_are_listed_to_load_up_front_and_as_read_only(server):
    tools = server.handle(request("tools/list"))["result"]["tools"]

    assert [tool["name"] for tool in tools] == ["echo"]
    assert tools[0]["_meta"] == {"anthropic/alwaysLoad": True}
    assert tools[0]["annotations"]["readOnlyHint"] is True


def test_a_tool_call_returns_text_content(server):
    reply = server.handle(request("tools/call", {"name": "echo", "arguments": {"text": "hi"}}))

    assert reply["result"] == {"content": [{"type": "text", "text": "hi"}], "isError": False}


@pytest.mark.parametrize(
    "arguments, message",
    [({}, "echo needs 'text'"), ({"text": "boom"}, "echo failed: RuntimeError")],
)
def test_tool_failures_are_reported_in_the_result(server, arguments, message):
    reply = server.handle(request("tools/call", {"name": "echo", "arguments": arguments}))

    assert reply["result"]["isError"] is True
    assert message in reply["result"]["content"][0]["text"]


def test_an_unknown_tool_is_a_protocol_error(server):
    reply = server.handle(request("tools/call", {"name": "nope", "arguments": {}}))

    assert reply["error"]["code"] == -32602


def test_an_unknown_method_is_method_not_found(server):
    # A dual-era client probes with server/discover and falls back to initialize on this error.
    reply = server.handle(request("server/discover"))

    assert reply["error"]["code"] == -32601


def test_the_stdio_loop_answers_each_line_and_reports_parse_errors(server):
    lines = [
        json.dumps(request("initialize", {"protocolVersion": "2025-11-25"})),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "{not json",
        json.dumps([1, 2]),
        "",
        json.dumps(request("tools/call", {"name": "echo", "arguments": {"text": "é"}}, 2)),
    ]
    out = io.StringIO()

    serve(server, io.StringIO("\n".join(lines) + "\n"), out)

    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [reply.get("id") for reply in replies] == [1, None, None, 2]
    assert replies[1]["error"]["code"] == -32700
    assert replies[2]["error"]["code"] == -32600
    assert replies[3]["result"]["content"][0]["text"] == "é"
