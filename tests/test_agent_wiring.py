"""Checks the LiveKit glue without connecting to LiveKit or any model provider."""
import asyncio
import json

from livekit.agents.llm.tool_context import RawFunctionTool
from livekit.agents.llm.utils import _prepare_function_arguments

from cafe_agent.agent import make_tools
from cafe_agent.cart import Cart
from cafe_agent.events import EventLog
from cafe_agent.prompt import build_instructions
from cafe_agent.tools import ToolRunner


def test_every_tool_is_a_raw_tool_with_our_schema(cat):
    tools = make_tools(ToolRunner(Cart(cat), EventLog()), cat)
    assert all(isinstance(t, RawFunctionTool) for t in tools)
    assert [t.info.name for t in tools] == ["add_item", "modify_item", "remove_item", "get_cart",
                                            "review_order", "confirm_order"]
    assert tools[0].info.raw_schema["parameters"]["properties"]["item_id"]["enum"][0] == "espresso"


def test_livekit_passes_raw_arguments_through_to_our_runner(cat):
    log = EventLog()
    tools = {t.info.name: t for t in make_tools(ToolRunner(Cart(cat), log), cat)}
    tool = tools["add_item"]
    args, kwargs = _prepare_function_arguments(fnc=tool, args_dict={"item_id": "latte", "size": "small"},
                                               call_ctx=None)
    out = json.loads(asyncio.run(tool(*args, **kwargs)))
    assert out["ok"] and out["cart"]["lines"][0]["item_id"] == "latte"
    assert [e.data["name"] for e in log.events if e.type == "tool.call"] == ["add_item"]


def test_each_tool_routes_to_its_own_name(cat):
    log = EventLog()
    tools = make_tools(ToolRunner(Cart(cat), log), cat)
    for t in tools:
        args, kwargs = _prepare_function_arguments(fnc=t, args_dict={}, call_ctx=None)
        asyncio.run(t(*args, **kwargs))
    assert [e.data["name"] for e in log.events if e.type == "tool.call"] == [t.info.name for t in tools]


def test_instructions_include_rules_and_full_menu(cat):
    text = build_instructions(cat)
    assert "review_order" in text and "confirm_order" in text
    for iid in cat.items:
        assert iid in text
