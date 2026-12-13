"""Serve one task's claims-desk tools over MCP, so any MCP-capable agent can be tested and then graded.

    arl mcp-serve --task T07 --trace runs/mcp/T07.jsonl
    arl grade runs/mcp/T07.jsonl

The ticket text is exposed as the server's instructions. Requires the optional extra: pip install
agent-reliability-lab[mcp].
"""

from __future__ import annotations

from pathlib import Path

from mcp import types
from mcp.server import Server

from . import __version__
from .agents.claude import system_prompt
from .environment.customer import ScriptedCustomer
from .environment.state import State
from .environment.tools import TOOL_SPECS, Environment
from .tasks import load_tasks
from .trace import Recorder, Trace, write_trace


class Session:
    """One graded episode driven by an external MCP client."""

    def __init__(self, task_id: str, trace_path: Path):
        tasks = {t.id: t for t in load_tasks()}
        if task_id not in tasks:
            raise ValueError(f"unknown task id {task_id!r}")
        self.task = tasks[task_id]
        self.trace_path = Path(trace_path)
        self.trace = Trace(task_id, "mcp-client", None, 0, [], {"transport": "mcp"})
        self.recorder = Recorder(self.trace)
        self.recorder.log("ticket", {"text": self.task.ticket})
        self.env = Environment(
            State.from_dict(self.task.initial_state), ScriptedCustomer(self.task.customer_script), self.recorder
        )
        self.closed = False

    def close(self, reason: str = "finished") -> None:
        if self.closed:
            return
        self.recorder.log("end", {"reason": reason, "message": "", "usage": {}, "cost": 0.0, "latency_s": 0.0})
        write_trace(self.trace, self.trace_path)
        self.closed = True


def build_server(task_id: str, trace_path: Path) -> tuple[Server, Session]:
    session = Session(task_id, trace_path)
    tools = [
        types.Tool(name=s["name"], description=s["description"], input_schema=s["input_schema"]) for s in TOOL_SPECS
    ]

    async def list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        outcome = session.env.call(params.name, params.arguments or {})
        if session.env.finished:
            session.close()
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=outcome.content)], is_error=outcome.is_error
        )

    server = Server(
        "kambridge-claims-desk",
        version=__version__,
        instructions=f"{system_prompt()}\n\nCustomer ticket: {session.task.ticket}",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    return server, session


def serve(task_id: str, trace_path: Path | None = None) -> None:
    import anyio
    from mcp.server.stdio import stdio_server

    server, session = build_server(task_id, trace_path or Path("runs") / "mcp" / f"{task_id}.jsonl")

    async def main() -> None:
        try:
            async with stdio_server() as (read_stream, write_stream):
                await server.run(read_stream, write_stream, server.create_initialization_options())
        finally:
            session.close(reason="finished" if session.env.finished else "error")

    anyio.run(main)
