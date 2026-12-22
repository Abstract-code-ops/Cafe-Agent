import { useEffect, useState } from "react";
import { type Menu, type MenuItem, getMenu } from "../api";
import { money } from "../state";
import { Icon } from "./Icon";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

const SIZE_SHORT: Record<string, string> = { small: "S", medium: "M", large: "L", single: "Single", double: "Double" };

function Prices({ item }: { item: MenuItem }) {
  if (!item.sizes.length) return <span className="tabular-nums">{money(item.price_cents ?? 0)}</span>;
  return (
    <span className="flex flex-wrap justify-end gap-x-2 tabular-nums">
      {item.sizes.map((s) => (
        <span key={s.name} title={s.name}>
          <span className="text-muted">{SIZE_SHORT[s.name] ?? s.name}</span> {money(s.price_cents).replace(".00", "")}
        </span>
      ))}
    </span>
  );
}

function Item({ item, ordered }: { item: MenuItem; ordered: boolean }) {
  const notes = [
    item.temperatures.length === 1 && item.temperatures[0] === "iced" ? "iced only" : item.temperatures.includes("iced") ? "hot or iced" : null,
    item.milk ? "any milk" : null,
  ].filter(Boolean);
  return (
    <li className={`-mx-2 rounded-md px-2 py-2 transition-colors duration-200 ${ordered ? "bg-highlight" : ""}`}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm font-semibold">
          {item.name}
          {ordered && <span className="sr-only"> (in your order)</span>}
        </span>
        <span className="shrink-0 text-xs">
          <Prices item={item} />
        </span>
      </div>
      {notes.length > 0 && <p className="text-xs text-muted">{notes.join(" · ")}</p>}
    </li>
  );
}

/** The café menu, for the customer to read while they order. Items already on the ticket are tinted. */
export function MenuSidebar({ ordered, onClose }: { ordered: Set<string>; onClose?: () => void }) {
  const [menu, setMenu] = useState<Menu | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    getMenu().then(setMenu, () => setFailed(true));
  }, []);

  const drinks = menu?.items.filter((i) => i.category === "drink") ?? [];
  const food = menu?.items.filter((i) => i.category === "food") ?? [];
  const extraMilks = menu?.milks.filter((m) => m.price_cents > 0) ?? [];
  const freeMilks = menu?.milks.filter((m) => m.price_cents === 0) ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 id="menu-title" className="font-display text-base">Menu</h2>
          <p className="text-xs text-muted">Order anything here by voice</p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="grid size-9 place-items-center rounded-full text-muted transition-colors hover:bg-ground hover:text-ink pointer-coarse:size-11"
            aria-label="Close the menu"
            autoFocus
          >
            <Icon name="close" className="size-5" />
          </button>
        )}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-5 pt-2">
        {failed && <p className="py-6 text-sm text-muted">Couldn't load the menu. Is the web server running?</p>}
        {!menu && !failed && <p className="py-6 text-sm text-muted" role="status">Loading the menu…</p>}
        {menu && (
          <>
            <section aria-labelledby="menu-drinks">
              <h3 id="menu-drinks" className="pb-1 pt-3 text-xs font-semibold text-muted">Coffee and tea</h3>
              <ul>{drinks.map((i) => <Item key={i.id} item={i} ordered={ordered.has(i.id)} />)}</ul>
            </section>
            <section aria-labelledby="menu-food">
              <h3 id="menu-food" className="pb-1 pt-4 text-xs font-semibold text-muted">From the bakery</h3>
              <ul>{food.map((i) => <Item key={i.id} item={i} ordered={ordered.has(i.id)} />)}</ul>
            </section>
            <section aria-labelledby="menu-extras" className="mt-4 border-t border-line pt-3 text-xs leading-relaxed">
              <h3 id="menu-extras" className="pb-1 font-semibold text-muted">Milk and extras</h3>
              <p className="pb-1 text-muted">Drinks come with {menu.default_milk} unless you ask.</p>
              <p className="flex justify-between gap-3">
                <span>{cap(freeMilks.map((m) => m.name.replace(" milk", "")).join(" or "))} milk</span>
                <span>free</span>
              </p>
              {extraMilks.length > 0 && (
                <p className="flex justify-between gap-3">
                  <span>{cap(extraMilks.map((m) => m.name.replace(" milk", "")).join(", "))} milk</span>
                  <span className="tabular-nums">+{money(extraMilks[0].price_cents)}</span>
                </p>
              )}
              {menu.modifiers.map((m) => (
                <p key={m.id} className="flex justify-between gap-3">
                  <span>{cap(m.name)}</span>
                  <span className="tabular-nums">{m.price_cents ? `+${money(m.price_cents)}` : "free"}</span>
                </p>
              ))}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
