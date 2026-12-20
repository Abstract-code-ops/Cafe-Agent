"""Menu catalog: the single source of truth for item IDs, options and prices.

All money is integer cents. Nothing here is decided by the LLM.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

MENU_PATH = Path(__file__).with_name("menu.json")


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str  # "drink" | "food"
    aliases: tuple[str, ...]
    sizes: dict[str, int] | None  # size -> base price; None = one size
    price_cents: int | None  # used when sizes is None
    milk: bool = False
    temperatures: tuple[str, ...] = ()
    modifiers: tuple[str, ...] = ()

    @property
    def needs_size(self) -> bool:
        return bool(self.sizes) and len(self.sizes) > 1

    @property
    def default_temperature(self) -> str | None:
        return self.temperatures[0] if self.temperatures else None

    def base_price(self, size: str | None) -> int:
        if self.sizes:
            return self.sizes[size] if size else 0
        return self.price_cents or 0


@dataclass(frozen=True)
class Option:
    id: str
    name: str
    price_cents: int
    aliases: tuple[str, ...] = ()


@dataclass
class Catalog:
    items: dict[str, Item]
    milks: dict[str, Option]
    modifiers: dict[str, Option]
    default_milk: str
    off_menu_terms: tuple[str, ...]
    currency: str = "USD"
    _price_set: set[int] = field(default_factory=set, repr=False)

    # ---- lookups -------------------------------------------------------
    @property
    def all_sizes(self) -> list[str]:
        seen: list[str] = []
        for item in self.items.values():
            for s in item.sizes or {}:
                if s not in seen:
                    seen.append(s)
        return seen

    @property
    def all_temperatures(self) -> list[str]:
        seen: list[str] = []
        for item in self.items.values():
            for t in item.temperatures:
                if t not in seen:
                    seen.append(t)
        return seen

    def unit_price(self, item_id: str, size: str | None, milk: str | None, modifiers: tuple[str, ...] | list[str]) -> int:
        item = self.items[item_id]
        price = item.base_price(size)
        if milk:
            price += self.milks[milk].price_cents
        for m in modifiers:
            price += self.modifiers[m].price_cents
        return price

    def menu_prices(self) -> set[int]:
        """Every price that can legitimately be quoted on its own (base prices and add-ons)."""
        if not self._price_set:
            s: set[int] = set()
            for item in self.items.values():
                s.update((item.sizes or {}).values())
                if item.price_cents is not None:
                    s.add(item.price_cents)
            s.update(o.price_cents for o in self.milks.values() if o.price_cents)
            s.update(o.price_cents for o in self.modifiers.values() if o.price_cents)
            self._price_set = s
        return set(self._price_set)

    def names_and_aliases(self) -> list[str]:
        out: list[str] = []
        for item in self.items.values():
            out.append(item.name)
            out.extend(item.aliases)
        return out

    def keyterms(self) -> list[str]:
        """Vocabulary to bias speech-to-text toward (item names, milks, modifiers)."""
        terms = {i.name for i in self.items.values()}
        terms |= {o.name for o in self.milks.values()}
        terms |= {o.name for o in self.modifiers.values()}
        terms |= {"oat", "almond", "soy", "skim", "decaf", "iced", "cortado", "chai"}
        # Sizes and the short words a customer uses to answer or finish ("large" was heard as "live").
        terms |= set(self.all_sizes)
        terms |= {"muffin", "croissant", "that's it", "that's all", "that's right"}
        # Things we don't sell: hearing "matcha" correctly lets the agent say we don't have it,
        # instead of mishearing it as something on the menu.
        terms |= {t for t in self.off_menu_terms if len(t) <= 32}
        return sorted(terms)

    def off_menu_pattern(self) -> re.Pattern[str]:
        terms = sorted(self.off_menu_terms, key=len, reverse=True)
        return re.compile(r"\b(" + "|".join(re.escape(t) for t in terms) + r")\b", re.IGNORECASE)

    # ---- rendering for the LLM prompt ---------------------------------
    def render_for_prompt(self) -> str:
        def money(c: int) -> str:
            return f"${c / 100:.2f}"

        lines = ["MENU (item_id: name — prices; options)"]
        for item in self.items.values():
            if item.sizes:
                price = ", ".join(f"{s} {money(p)}" for s, p in item.sizes.items())
            else:
                price = money(item.price_cents or 0) + (" (one size)" if item.category == "drink" else "")
            opts = []
            if item.milk:
                opts.append("milk choice")
            if len(item.temperatures) > 1:
                opts.append("/".join(item.temperatures))
            elif item.temperatures == ("iced",):
                opts.append("iced only")
            if item.modifiers:
                opts.append("modifiers: " + ", ".join(item.modifiers))
            lines.append(f"- {item.id}: {item.name} — {price}" + (f"; {'; '.join(opts)}" if opts else ""))
        lines.append("MILKS: " + ", ".join(
            f"{k} (+{money(o.price_cents)})" if o.price_cents else f"{k}" for k, o in self.milks.items()
        ) + f". Default milk: {self.default_milk}.")
        lines.append("MODIFIERS: " + ", ".join(
            f"{k} (+{money(o.price_cents)})" if o.price_cents else f"{k} (free)" for k, o in self.modifiers.items()
        ))
        return "\n".join(lines)


def _option(oid: str, raw: dict) -> Option:
    return Option(id=oid, name=raw["name"], price_cents=raw["price_cents"], aliases=tuple(raw.get("aliases", [])))


def load_catalog(path: Path | str = MENU_PATH) -> Catalog:
    raw = json.loads(Path(path).read_text())
    items = {
        iid: Item(
            id=iid,
            name=r["name"],
            category=r["category"],
            aliases=tuple(r.get("aliases", [])),
            sizes=r.get("sizes"),
            price_cents=r.get("price_cents"),
            milk=r.get("milk", False),
            temperatures=tuple(r.get("temperatures", [])),
            modifiers=tuple(r.get("modifiers", [])),
        )
        for iid, r in raw["items"].items()
    }
    catalog = Catalog(
        items=items,
        milks={k: _option(k, v) for k, v in raw["milks"].items()},
        modifiers={k: _option(k, v) for k, v in raw["modifiers"].items()},
        default_milk=raw["default_milk"],
        off_menu_terms=tuple(raw.get("off_menu_terms", [])),
        currency=raw.get("currency", "USD"),
    )
    _validate_catalog(catalog)
    return catalog


def _validate_catalog(c: Catalog) -> None:
    if c.default_milk not in c.milks:
        raise ValueError(f"default_milk {c.default_milk!r} not in milks")
    for item in c.items.values():
        if not item.sizes and item.price_cents is None:
            raise ValueError(f"{item.id}: needs sizes or price_cents")
        for m in item.modifiers:
            if m not in c.modifiers:
                raise ValueError(f"{item.id}: unknown modifier {m!r}")


@lru_cache(maxsize=1)
def default_catalog() -> Catalog:
    return load_catalog()
