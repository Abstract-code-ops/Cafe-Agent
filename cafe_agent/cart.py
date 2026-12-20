"""Server-side order state. The only way the order changes is through these methods.

Phases:
  ordering  ->  (review_order)  ->  awaiting_confirmation  ->  (confirm_order)  ->  confirmed
Any change while awaiting_confirmation drops back to ordering, so the order must be read back again.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .menu import Catalog

MAX_QUANTITY = 20


class Phase(str, Enum):
    ORDERING = "ordering"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    CONFIRMED = "confirmed"


class CartError(Exception):
    """A rejected operation.

    kind = "invalid": the call itself was wrong (option not valid for the item, unknown line).
           Counts against tool correctness.
    kind = "state":   the call was well-formed but not allowed right now (size still missing,
           confirming before a readback). The agent should ask or read back, then retry.
    """

    def __init__(self, kind: str, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.kind, self.code, self.message, self.hint = kind, code, message, hint

    def to_dict(self) -> dict:
        return {"ok": False, "kind": self.kind, "error": self.code, "message": self.message, "hint": self.hint}


@dataclass
class Line:
    line_id: str
    item_id: str
    quantity: int
    size: str | None
    milk: str | None
    temperature: str | None
    modifiers: tuple[str, ...] = ()

    def config(self) -> tuple:
        return (self.item_id, self.size, self.milk, self.temperature, tuple(sorted(self.modifiers)))


@dataclass
class Cart:
    catalog: Catalog
    lines: dict[str, Line] = field(default_factory=dict)
    phase: Phase = Phase.ORDERING
    version: int = 0
    reviewed_version: int | None = None
    _next_id: int = 1

    # ---- mutations ---------------------------------------------------
    def add_item(self, item_id: str, quantity: int = 1, size: str | None = None, milk: str | None = None,
                 temperature: str | None = None, modifiers: list[str] | tuple[str, ...] = ()) -> Line:
        self._ensure_mutable()
        self._check_quantity(quantity)
        line = self._build_line("pending", item_id, quantity, size, milk, temperature, tuple(modifiers))
        for existing in self.lines.values():  # identical config -> bump quantity ("another one of those")
            if existing.config() == line.config():
                self._check_quantity(existing.quantity + quantity)
                existing.quantity += quantity
                self._changed()
                return existing
        line.line_id = f"L{self._next_id}"
        self._next_id += 1
        self.lines[line.line_id] = line
        self._changed()
        return line

    def modify_item(self, line_id: str, quantity: int | None = None, size: str | None = None,
                    milk: str | None = None, temperature: str | None = None,
                    add_modifiers: list[str] | tuple[str, ...] = (),
                    remove_modifiers: list[str] | tuple[str, ...] = ()) -> Line:
        self._ensure_mutable()
        cur = self._get(line_id)
        if quantity is not None:
            self._check_quantity(quantity)
        for m in remove_modifiers:
            if m not in cur.modifiers:
                raise CartError("invalid", "modifier_not_on_line", f"{line_id} has no {m}.",
                                f"Line modifiers: {list(cur.modifiers) or 'none'}.")
        mods = tuple(m for m in cur.modifiers if m not in remove_modifiers)
        mods += tuple(m for m in add_modifiers if m not in mods)
        new = self._build_line(
            line_id, cur.item_id,
            quantity if quantity is not None else cur.quantity,
            size if size is not None else cur.size,
            milk if milk is not None else cur.milk,
            temperature if temperature is not None else cur.temperature,
            mods,
        )
        if new == cur:
            return cur
        self.lines[line_id] = new
        self._changed()
        return new

    def remove_item(self, line_id: str) -> Line:
        self._ensure_mutable()
        line = self._get(line_id)
        del self.lines[line_id]
        self._changed()
        return line

    # ---- review / confirm --------------------------------------------
    def review_order(self) -> dict:
        if self.phase is Phase.CONFIRMED:
            raise CartError("state", "already_confirmed", "The order is already confirmed.")
        if not self.lines:
            raise CartError("state", "empty_order", "There is nothing in the order to review.",
                            "Ask what the customer would like.")
        self.phase = Phase.AWAITING_CONFIRMATION
        self.reviewed_version = self.version
        return {"readback": self.readback(), "total_cents": self.total_cents()}

    def confirm_order(self) -> dict:
        if self.phase is Phase.CONFIRMED:
            raise CartError("state", "already_confirmed", "The order is already confirmed.")
        if self.phase is not Phase.AWAITING_CONFIRMATION or self.reviewed_version != self.version:
            raise CartError("state", "not_reviewed", "The current order has not been read back to the customer.",
                            "Call review_order, read it back, and wait for an explicit yes.")
        self.phase = Phase.CONFIRMED
        return {"total_cents": self.total_cents()}

    # ---- views -------------------------------------------------------
    def line_total(self, line: Line) -> int:
        return self.unit_price(line) * line.quantity

    def unit_price(self, line: Line) -> int:
        return self.catalog.unit_price(line.item_id, line.size, line.milk, line.modifiers)

    def total_cents(self) -> int:
        return sum(self.line_total(l) for l in self.lines.values())

    def describe(self, line: Line) -> str:
        item = self.catalog.items[line.item_id]
        parts = [str(line.quantity)]
        if line.size and item.needs_size:
            parts.append(line.size)
        if line.temperature == "iced" and len(item.temperatures) > 1:
            parts.append("iced")
        if line.milk and line.milk != self.catalog.default_milk:
            parts.append(self.catalog.milks[line.milk].name.replace(" milk", ""))
        name = item.name.lower()
        parts.append(name if line.quantity == 1 else name + "s")
        if line.modifiers:
            parts.append("with " + " and ".join(self.catalog.modifiers[m].name for m in line.modifiers))
        return " ".join(parts)

    def readback(self) -> str:
        items = [self.describe(l) for l in self.lines.values()]
        listed = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
        return f"{listed}. Your total will be ${self.total_cents() / 100:.2f}. Is that okay?"

    def snapshot(self) -> dict:
        return {
            "version": self.version,
            "phase": self.phase.value,
            "lines": [
                {
                    "line_id": l.line_id, "item_id": l.item_id, "name": self.catalog.items[l.item_id].name,
                    "quantity": l.quantity, "size": l.size, "milk": l.milk, "temperature": l.temperature,
                    "modifiers": list(l.modifiers), "unit_price_cents": self.unit_price(l),
                    "line_total_cents": self.line_total(l), "description": self.describe(l),
                }
                for l in self.lines.values()
            ],
            "total_cents": self.total_cents(),
        }

    # ---- internals ---------------------------------------------------
    def _changed(self) -> None:
        self.version += 1
        if self.phase is Phase.AWAITING_CONFIRMATION:
            self.phase = Phase.ORDERING  # order changed after readback: read back again

    def _ensure_mutable(self) -> None:
        if self.phase is Phase.CONFIRMED:
            raise CartError("state", "already_confirmed", "The order is already confirmed and can't change.")

    def _get(self, line_id: str) -> Line:
        if line_id not in self.lines:
            raise CartError("invalid", "line_not_found", f"No line {line_id!r} in the order.",
                            f"Current lines: {list(self.lines) or 'none'}. Call get_cart if unsure.")
        return self.lines[line_id]

    @staticmethod
    def _check_quantity(q: int) -> None:
        if not isinstance(q, int) or isinstance(q, bool) or q < 1:
            raise CartError("invalid", "bad_quantity", "Quantity must be a whole number of at least 1.",
                            "To take something off the order use remove_item.")
        if q > MAX_QUANTITY:
            raise CartError("invalid", "bad_quantity", f"Quantity over {MAX_QUANTITY} is not allowed.")

    def _build_line(self, line_id: str, item_id: str, quantity: int, size: str | None, milk: str | None,
                    temperature: str | None, modifiers: tuple[str, ...]) -> Line:
        cat = self.catalog
        item = cat.items.get(item_id)
        if item is None:
            raise CartError("invalid", "unknown_item", f"{item_id!r} is not on the menu.",
                            "Only use item_id values from the menu. Offer an alternative.")
        # size
        if item.sizes:
            if size is None:
                if item.needs_size:
                    raise CartError("state", "missing_size", f"{item.name} needs a size.",
                                    f"Ask the customer: {', '.join(item.sizes)}.")
                size = next(iter(item.sizes))
            elif size not in item.sizes:
                raise CartError("invalid", "invalid_size", f"{item.name} doesn't come in {size}.",
                                f"Available sizes: {', '.join(item.sizes)}.")
        elif size is not None:
            raise CartError("invalid", "invalid_size", f"{item.name} comes in one size only.", "Leave size empty.")
        # milk
        if item.milk:
            milk = milk or cat.default_milk
            if milk not in cat.milks:
                raise CartError("invalid", "invalid_milk", f"We don't have {milk}.",
                                f"Milks: {', '.join(cat.milks)}.")
        elif milk is not None:
            raise CartError("invalid", "invalid_milk", f"{item.name} doesn't take milk.", "Leave milk empty.")
        # temperature
        if item.temperatures:
            temperature = temperature or item.default_temperature
            if temperature not in item.temperatures:
                raise CartError("invalid", "invalid_temperature", f"{item.name} can't be {temperature}.",
                                f"Options: {', '.join(item.temperatures)}.")
        elif temperature is not None:
            raise CartError("invalid", "invalid_temperature", f"{item.name} has no temperature option.",
                            "Leave temperature empty.")
        # modifiers
        if len(set(modifiers)) != len(modifiers):
            raise CartError("invalid", "duplicate_modifier", "A modifier was listed twice.",
                            "Use quantity for more drinks; each modifier once per line.")
        for m in modifiers:
            if m not in item.modifiers:
                allowed = ", ".join(item.modifiers) or "none"
                raise CartError("invalid", "invalid_modifier", f"{item.name} can't have {m}.",
                                f"Allowed: {allowed}.")
        return Line(line_id, item_id, quantity, size, milk, temperature, tuple(modifiers))
