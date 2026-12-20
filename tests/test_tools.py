from cafe_agent.tools import tool_schemas


def test_schemas_are_closed_and_use_catalog_enums(cat):
    schemas = {s["name"]: s for s in tool_schemas(cat)}
    assert set(schemas) == {"add_item", "modify_item", "remove_item", "get_cart", "review_order", "confirm_order"}
    for s in schemas.values():
        assert s["parameters"]["additionalProperties"] is False
        assert s["description"]
    add = schemas["add_item"]["parameters"]
    assert add["required"] == ["item_id"]
    assert set(add["properties"]["item_id"]["enum"]) == set(cat.items)


def test_successful_add_logs_call_result_and_snapshot(sim):
    res = sim.tool("add_item", item_id="latte", size="medium", milk="oat")
    assert res["ok"] and res["cart"]["total_cents"] == 535
    types = [e.type for e in sim.events]
    assert types[-3:] == ["tool.call", "tool.result", "cart.snapshot"]


def test_schema_violation_is_invalid_and_cart_untouched(sim):
    for args in ({"item_id": "matcha"}, {"item_id": "latte", "size": "venti"},
                 {"item_id": "latte", "size": "small", "quantity": "two"},
                 {"item_id": "latte", "size": "small", "price": 1}):
        res = sim.tool("add_item", **args)
        assert res == {**res, "ok": False, "kind": "invalid", "error": "schema_error"}
    assert sim.cart.version == 0
    assert not any(e.type == "cart.snapshot" for e in sim.events)


def test_unknown_tool(sim):
    res = sim.tool("refund_order")
    assert (res["kind"], res["error"]) == ("invalid", "unknown_tool")


def test_state_error_is_logged_with_kind(sim):
    sim.tool("add_item", item_id="latte")
    err = [e for e in sim.events if e.type == "tool.error"][-1]
    assert (err.data["kind"], err.data["error"]) == ("state", "missing_size")


def test_errors_still_return_the_cart(sim):
    sim.tool("add_item", item_id="cortado")
    res = sim.tool("remove_item", line_id="L7")
    assert res["cart"]["lines"][0]["item_id"] == "cortado"


def test_read_only_tools_do_not_snapshot(sim):
    sim.tool("add_item", item_id="cortado")
    n = len([e for e in sim.events if e.type == "cart.snapshot"])
    sim.tool("get_cart")
    assert len([e for e in sim.events if e.type == "cart.snapshot"]) == n


def test_review_returns_readback_text(sim):
    sim.tool("add_item", item_id="croissant", quantity=2)
    res = sim.tool("review_order")
    assert res["readback"] == "2 butter croissants. Your total will be $7.00. Is that okay?"
