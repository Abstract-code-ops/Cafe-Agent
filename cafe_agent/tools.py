"""The LLM-facing tools.

Each tool's arguments are a Pydantic model built from the catalog, so the JSON Schema
sent to the LLM and the validation the evaluator relies on are the same object.
Every call is logged (tool.call -> tool.result | tool.error, plus cart.snapshot on change).
"""
from __future__ import annotations

import itertools
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from .cart import Cart, CartError
from .events import EventLog
from .menu import Catalog

MUTATING_TOOLS = {"add_item", "modify_item", "remove_item"}


def _lit(values: list[str]) -> Any:
    return Literal[tuple(values)]  # type: ignore[valid-type]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def build_arg_models(cat: Catalog) -> dict[str, type[BaseModel]]:
    ItemId = _lit(list(cat.items))
    Size = _lit(cat.all_sizes)
    Milk = _lit(list(cat.milks))
    Temp = _lit(cat.all_temperatures)
    Mod = _lit(list(cat.modifiers))

    return {
        "add_item": create_model(
            "AddItem", __base__=_Strict,
            item_id=(ItemId, Field(description="Menu item_id.")),
            quantity=(int, Field(1, ge=1, le=20, description="How many of this exact item.")),
            size=(Optional[Size], Field(None, description="Required when the item has more than one size.")),
            milk=(Optional[Milk], Field(None, description="Milk drinks only. Omit for the default.")),
            temperature=(Optional[Temp], Field(None, description="Only if the customer asked for it.")),
            modifiers=(list[Mod], Field(default_factory=list, description="Each at most once.")),
        ),
        "modify_item": create_model(
            "ModifyItem", __base__=_Strict,
            line_id=(str, Field(pattern=r"^L\d+$", description="line_id from the cart, e.g. L2.")),
            quantity=(Optional[int], Field(None, ge=1, le=20, description="New total quantity for the line.")),
            size=(Optional[Size], None),
            milk=(Optional[Milk], None),
            temperature=(Optional[Temp], None),
            add_modifiers=(list[Mod], Field(default_factory=list)),
            remove_modifiers=(list[Mod], Field(default_factory=list)),
        ),
        "remove_item": create_model(
            "RemoveItem", __base__=_Strict,
            line_id=(str, Field(pattern=r"^L\d+$", description="line_id to remove entirely.")),
        ),
        "get_cart": create_model("GetCart", __base__=_Strict),
        "review_order": create_model("ReviewOrder", __base__=_Strict),
        "confirm_order": create_model("ConfirmOrder", __base__=_Strict),
    }


DESCRIPTIONS = {
    "add_item": "Add a menu item to the order. If an identical line exists its quantity goes up. "
                "Returns the whole cart.",
    "modify_item": "Change an existing line (quantity, size, milk, temperature, modifiers). "
                   "Use this for any change of mind about an item already in the cart. Returns the whole cart.",
    "remove_item": "Remove a whole line from the order. To reduce a quantity use modify_item instead.",
    "get_cart": "Return the current cart. Use it if you are unsure what is in the order.",
    "review_order": "Call when the customer says they are done, and again after any later change. Returns "
                    "the readback text: say it exactly the first time; after a later change say only "
                    "the change and the new total.",
    "confirm_order": "Call only after review_order and after the customer explicitly says yes. "
                     "Fails if anything changed since the readback. After it succeeds, say one short "
                     "goodbye; the call then ends automatically.",
}


def tool_schemas(cat: Catalog) -> list[dict]:
    """Raw function schemas ({name, description, parameters}) for the LLM."""
    out = []
    for name, model in build_arg_models(cat).items():
        params = model.model_json_schema()
        params.pop("title", None)
        for prop in params.get("properties", {}).values():
            prop.pop("title", None)
        params.setdefault("properties", {})
        params["additionalProperties"] = False
        out.append({"name": name, "description": DESCRIPTIONS[name], "parameters": params})
    return out


class ToolRunner:
    def __init__(self, cart: Cart, log: EventLog):
        self.cart, self.log = cart, log
        self.models = build_arg_models(cart.catalog)
        self._ids = itertools.count(1)

    def call(self, name: str, raw_args: dict | None) -> dict:
        call_id = f"c{next(self._ids)}"
        raw_args = raw_args or {}
        self.log.emit("tool.call", call_id=call_id, name=name, args=raw_args)

        model = self.models.get(name)
        if model is None:
            return self._error(call_id, name, CartError("invalid", "unknown_tool", f"No tool named {name!r}."))
        try:
            args = model.model_validate(raw_args)
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'args'}: {err['msg']}" for err in e.errors())
            return self._error(call_id, name, CartError("invalid", "schema_error", msg,
                                                        "Fix the arguments to match the tool schema."))

        before = self.cart.version
        try:
            result = self._dispatch(name, args)
        except CartError as e:
            return self._error(call_id, name, e)

        result = {"ok": True, **result, "cart": self.cart.snapshot()}
        self.log.emit("tool.result", call_id=call_id, name=name, result=result)
        if self.cart.version != before or name in ("review_order", "confirm_order"):
            self.log.emit("cart.snapshot", **self.cart.snapshot())
        return result

    def _dispatch(self, name: str, a: BaseModel) -> dict:
        c = self.cart
        if name == "add_item":
            line = c.add_item(a.item_id, a.quantity, a.size, a.milk, a.temperature, a.modifiers)
            return {"line_id": line.line_id}
        if name == "modify_item":
            line = c.modify_item(a.line_id, a.quantity, a.size, a.milk, a.temperature,
                                 a.add_modifiers, a.remove_modifiers)
            return {"line_id": line.line_id}
        if name == "remove_item":
            line = c.remove_item(a.line_id)
            return {"removed": line.line_id}
        if name == "get_cart":
            return {}
        if name == "review_order":
            return c.review_order()
        if name == "confirm_order":
            return c.confirm_order()
        raise CartError("invalid", "unknown_tool", f"No tool named {name!r}.")

    def _error(self, call_id: str, name: str, e: CartError) -> dict:
        self.log.emit("tool.error", call_id=call_id, name=name, kind=e.kind, error=e.code, message=e.message)
        return {**e.to_dict(), "cart": self.cart.snapshot()}
