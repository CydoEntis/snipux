"""The MCP server's JSON-RPC: what each message is answered with. No Qt."""

from __future__ import annotations

import json

import pytest

from snipux.mcp.protocol import (
    INVALID_PARAMS, INVALID_REQUEST, METHOD_NOT_FOUND, PARSE_ERROR, ProtocolError, Server,
    decode, encode,
)
from snipux.mcp.toolbox import Tool, ToolBox, ToolError, text_content


def _echo(arguments):
    return [text_content(f"heard {arguments.get('word')}")]


def _refuse(arguments):
    raise ToolError("That cannot be done here.")


def _break(arguments):
    raise RuntimeError("wires crossed")


ECHO = Tool(
    "echo", "Says it back.",
    {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]},
    _echo,
)


def server(*tools, closers=()):
    return Server(ToolBox(list(tools) or [ECHO], closers=list(closers)), "snipux", "9.9.9")


def request(method, request_id=1, **params):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params:
        message["params"] = params
    return message


class TestInitialize:
    def test_it_says_who_it_is_and_that_it_has_tools(self):
        result = server().answer(request("initialize", protocolVersion="2025-06-18"))["result"]

        assert result["protocolVersion"] == "2025-06-18"
        assert result["capabilities"] == {"tools": {}}
        assert result["serverInfo"] == {"name": "snipux", "version": "9.9.9"}

    def test_an_older_version_it_speaks_is_echoed(self):
        result = server().answer(request("initialize", protocolVersion="2024-11-05"))["result"]

        assert result["protocolVersion"] == "2024-11-05"

    def test_a_version_it_does_not_know_gets_its_newest(self):
        result = server().answer(request("initialize", protocolVersion="1999-01-01"))["result"]

        assert result["protocolVersion"] == "2025-06-18"


class TestOtherMethods:
    def test_ping_is_answered_with_an_empty_result(self):
        assert server().answer(request("ping", 7)) == {"jsonrpc": "2.0", "id": 7, "result": {}}

    def test_tools_are_listed_with_their_schemas(self):
        tools = server().answer(request("tools/list"))["result"]["tools"]

        assert tools == [{
            "name": "echo", "description": "Says it back.", "inputSchema": ECHO.input_schema,
        }]

    def test_an_unknown_method_is_an_error(self):
        reply = server().answer(request("resources/list", 3))

        assert reply["id"] == 3
        assert reply["error"]["code"] == METHOD_NOT_FOUND

    @pytest.mark.parametrize("method", ["notifications/initialized", "anything/else"])
    def test_a_notification_is_never_answered(self, method):
        assert server().answer({"jsonrpc": "2.0", "method": method}) is None

    def test_a_response_from_the_client_is_not_answered(self):
        assert server().answer({"jsonrpc": "2.0", "id": 4, "result": {}}) is None

    def test_a_request_with_no_method_is_invalid(self):
        assert server().answer({"jsonrpc": "2.0", "id": 4})["error"]["code"] == INVALID_REQUEST

    def test_params_that_are_not_an_object_are_invalid(self):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": [1]}

        assert server().answer(message)["error"]["code"] == INVALID_PARAMS


class TestToolCalls:
    def test_a_call_runs_the_tool(self):
        result = server().answer(request("tools/call", name="echo", arguments={"word": "hi"}))

        assert result["result"] == {"content": [text_content("heard hi")], "isError": False}

    def test_an_unknown_tool_is_a_protocol_error(self):
        reply = server().answer(request("tools/call", name="nothing"))

        assert reply["error"]["code"] == INVALID_PARAMS
        assert "nothing" in reply["error"]["message"]

    def test_arguments_that_are_not_an_object_are_a_protocol_error(self):
        reply = server().answer(request("tools/call", name="echo", arguments="hi"))

        assert reply["error"]["code"] == INVALID_PARAMS

    def test_a_tool_that_cannot_do_it_says_why_as_a_result(self):
        refuse = Tool("refuse", "No.", {"type": "object", "properties": {}}, _refuse)

        result = server(refuse).answer(request("tools/call", name="refuse"))["result"]

        assert result == {"content": [text_content("That cannot be done here.")], "isError": True}

    def test_a_tool_that_breaks_is_still_a_result(self, capsys):
        broken = Tool("broken", "Breaks.", {"type": "object", "properties": {}}, _break)

        result = server(broken).answer(request("tools/call", name="broken"))["result"]

        assert result["isError"] is True
        assert "wires crossed" in result["content"][0]["text"]
        assert "wires crossed" in capsys.readouterr().err

    def test_an_argument_the_tool_does_not_take_is_named(self):
        result = server().answer(
            request("tools/call", name="echo", arguments={"word": "a", "colour": "red"})
        )["result"]

        assert result["isError"] is True
        assert "'colour'" in result["content"][0]["text"]

    def test_a_missing_argument_is_named(self):
        result = server().answer(request("tools/call", name="echo", arguments={}))["result"]

        assert result["isError"] is True
        assert "'word'" in result["content"][0]["text"]

    def test_closing_runs_every_closer_even_after_one_fails(self, capsys):
        ran = []

        def failing():
            ran.append("first")
            raise OSError("gone")

        server(closers=[failing, lambda: ran.append("second")]).close()

        assert ran == ["first", "second"]


class TestLines:
    def test_a_line_is_decoded(self):
        assert decode(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n')["method"] == "ping"

    @pytest.mark.parametrize(
        "line, code",
        [
            (b"not json\n", PARSE_ERROR),
            (b"\xff\xfe\n", PARSE_ERROR),
            (b"[1, 2]\n", INVALID_REQUEST),
            (b'{"id": 1, "method": "ping"}\n', INVALID_REQUEST),
        ],
    )
    def test_what_is_not_a_message_is_refused(self, line, code):
        with pytest.raises(ProtocolError) as refused:
            decode(line)

        assert refused.value.code == code

    def test_an_encoded_message_is_one_line_however_many_its_text_has(self):
        line = encode({"jsonrpc": "2.0", "id": 1, "result": {"text": "one\ntwo\r\nthree"}})

        assert line.endswith(b"\n")
        assert line.count(b"\n") == 1
        assert json.loads(line)["result"]["text"] == "one\ntwo\r\nthree"
