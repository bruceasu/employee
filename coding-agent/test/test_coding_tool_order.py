import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

class CodingToolOrderTest(unittest.IsolatedAsyncioTestCase):
    async def test_effects_and_reads_preserve_order(self):
        from agents import FunctionTool
        from aiw_worker.models.openai_api_runtime import ToolContext, _tool_batch
        order = []
        async def invoke(ctx, args):
            order.append((ctx.tool_name, "start"))
            await asyncio.sleep(0.01)
            order.append((ctx.tool_name, "end"))
            return "ok"
        tools = [FunctionTool(name=n, description=n, params_json_schema={"type":"object","properties":{}}, on_invoke_tool=invoke) for n in ("write", "read")]
        calls = [{"name":n,"call_id":n,"arguments":"{}"} for n in ("write", "read")]
        context = ToolContext(SimpleNamespace(attempt=SimpleNamespace(check=Mock(), evidence=Mock())), 1024, 1000)
        await _tool_batch(context, tools, calls, parallel=True)
        self.assertEqual(order, [("write","start"),("write","end"),("read","start"),("read","end")])
