"""What a tool is, and the set of them the server offers. No Qt here either."""

from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass
from typing import Callable


class ToolError(Exception):
    """A tool could not do what it was asked. The message is the whole
    answer the model gets, so it says what happened and what to do instead."""


@dataclass(frozen=True)
class Tool:
    """`run` takes the call's arguments and returns MCP content blocks."""

    name: str
    description: str
    input_schema: dict
    run: Callable[[dict], list[dict]]

    def spec(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


def text_content(text: str) -> dict:
    return {"type": "text", "text": text}


def failed(sentence: str) -> dict:
    return {"content": [text_content(sentence)], "isError": True}


class ToolBox:
    """`closers` run when the server stops: a recording still going is
    finished rather than left to a recorder nobody will ever stop."""

    def __init__(
        self,
        tools: list[Tool],
        closers: list[Callable[[], None]] = (),
        refusal: Callable[[], str] = lambda: "",
    ):
        self._tools = {tool.name: tool for tool in tools}
        self._closers = list(closers)
        # Why no tool may run just now, asked at every call; empty to go on.
        self._refusal = refusal

    def specs(self) -> list[dict]:
        return [tool.spec() for tool in self._tools.values()]

    def has(self, name: str) -> bool:
        return name in self._tools

    def call(self, name: str, arguments: dict) -> dict:
        tool = self._tools[name]
        refusal = self._refusal()
        if refusal:
            return failed(refusal)
        try:
            _check_names(tool, arguments)
            content = tool.run(arguments)
        except ToolError as exc:
            return failed(str(exc))
        except Exception as exc:  # noqa: BLE001 - boundary: the server must keep answering
            print(f"snipux mcp: {name} failed", file=sys.stderr)
            traceback.print_exc()
            return failed(f"Snipux could not do that: {exc}")
        return {"content": content, "isError": False}

    def close(self) -> None:
        for close in self._closers:
            try:
                close()
            except Exception:  # noqa: BLE001 - every closer runs, whatever one does
                traceback.print_exc()


def _check_names(tool: Tool, arguments: dict) -> None:
    """The argument names the schema has no room for, and those it needs.

    Only names: each tool checks its own values, where it can say what was
    wrong with one in terms of what it is for.
    """
    known = tool.input_schema.get("properties", {})
    unknown = sorted(set(arguments) - set(known))
    if unknown:
        raise ToolError(
            f"{tool.name} has no argument {', '.join(map(repr, unknown))}. "
            f"It takes: {', '.join(known) or 'nothing'}."
        )
    missing = [name for name in tool.input_schema.get("required", ()) if name not in arguments]
    if missing:
        raise ToolError(f"{tool.name} needs {', '.join(map(repr, missing))}.")
