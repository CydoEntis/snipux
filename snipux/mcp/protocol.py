"""MCP's JSON-RPC 2.0, one message per line, and the four methods snipux answers.

Written by hand rather than with an MCP SDK: the stdio transport is a line of
JSON in and a line of JSON out, and a fourth dependency is not worth that
(CLAUDE.md). Nothing here imports Qt, so every reply can be checked against
plain dictionaries.

Two kinds of failure, kept apart as the specification keeps them: a message
that is not a request snipux can take -- bad JSON, an unknown method, a call to
a tool that does not exist -- is a JSON-RPC error. A tool that ran and could
not do what it was asked answers with a result whose `isError` is true, in a
sentence the model can act on (`toolbox.ToolBox.call`).
"""

from __future__ import annotations

import json
from typing import Callable

from .toolbox import ToolBox

# Newest first. A client asking for one of these gets it echoed back; any
# other gets the newest, and decides for itself whether it can carry on.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


class ProtocolError(Exception):
    """A message that has to be answered with a JSON-RPC error."""

    def __init__(self, code: int, message: str, request_id: object = None):
        super().__init__(message)
        self.code = code
        self.request_id = request_id


def decode(line: bytes) -> dict:
    """One line from the client as a message, or `ProtocolError` saying why
    it is not one. A batch (a JSON array) is refused: 2025-06-18 took them out."""
    try:
        message = json.loads(line)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProtocolError(PARSE_ERROR, f"Parse error: {exc}") from exc
    if not isinstance(message, dict):
        raise ProtocolError(INVALID_REQUEST, "Invalid request: expected a JSON object")
    if message.get("jsonrpc") != "2.0":
        raise ProtocolError(
            INVALID_REQUEST, 'Invalid request: "jsonrpc" must be "2.0"', message.get("id")
        )
    return message


def encode(message: dict) -> bytes:
    """`message` as one line. `json.dumps` escapes every newline inside a
    string, so the only one is the one that ends it."""
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def error_reply(request_id: object, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def is_tool_call(message: dict) -> bool:
    return message.get("method") == "tools/call" and "id" in message


class Server:
    """Answers one message at a time. `name` and `version` are what
    `initialize` says the server is."""

    def __init__(self, tools: ToolBox, name: str, version: str):
        self._tools = tools
        self._info = {"name": name, "version": version}
        self._methods: dict[str, Callable[[dict], dict]] = {
            "initialize": self._initialize,
            "ping": lambda params: {},
            "tools/list": lambda params: {"tools": self._tools.specs()},
            "tools/call": self._call_tool,
        }

    def answer(self, message: dict) -> dict | None:
        """The reply to `message`, or None when it gets none: a notification,
        or a response to a request this server never sends."""
        method = message.get("method")
        if not isinstance(method, str):
            if "id" in message and "result" not in message and "error" not in message:
                return error_reply(message["id"], INVALID_REQUEST, 'Invalid request: no "method"')
            return None
        if "id" not in message:
            return None
        request_id = message["id"]
        handler = self._methods.get(method)
        if handler is None:
            return error_reply(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        try:
            result = handler(self._params(message))
        except ProtocolError as exc:
            return error_reply(request_id, exc.code, str(exc))
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def close(self) -> None:
        self._tools.close()

    @staticmethod
    def _params(message: dict) -> dict:
        params = message.get("params", {})
        if params is None:
            return {}
        if not isinstance(params, dict):
            raise ProtocolError(INVALID_PARAMS, 'Invalid params: "params" must be an object')
        return params

    def _initialize(self, params: dict) -> dict:
        asked = params.get("protocolVersion")
        version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": self._info,
            "instructions": _INSTRUCTIONS,
        }

    def _call_tool(self, params: dict) -> dict:
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str):
            raise ProtocolError(INVALID_PARAMS, 'Invalid params: "name" must be a string')
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise ProtocolError(INVALID_PARAMS, 'Invalid params: "arguments" must be an object')
        if not self._tools.has(name):
            raise ProtocolError(INVALID_PARAMS, f"Unknown tool: {name}")
        return self._tools.call(name, arguments)


_INSTRUCTIONS = (
    "Snipux takes screenshots and screen recordings of this computer, and "
    "annotates and beautifies pictures. Positions on the screen are logical "
    "pixels in virtual-desktop coordinates (list_screens shows how the screens "
    "sit in that space); positions in a picture are that picture's own pixels. "
    "Every file is written to disk and its path is in the reply."
)
