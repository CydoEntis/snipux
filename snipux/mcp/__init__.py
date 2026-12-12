"""An MCP server, so an AI tool can take screenshots, record the screen, and
annotate and beautify pictures through Snipux (`snipux mcp`, docs/MCP.md).

`protocol` and `toolbox` are the protocol and know no Qt; `session` and
`streams` carry it over stdio on the UI thread; `tools/` is what it can do,
over the same backends the app uses.
"""

from .server import run, serve

__all__ = ["run", "serve"]
