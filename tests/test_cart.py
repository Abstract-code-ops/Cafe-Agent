import pytest

from cafe_agent.cart import Cart, CartError, Phase


def err(fn, *a, **kw) -> CartError:
    with pytest.raises(CartError) as e:
        fn(*a, **kw)
    return e.value


# ---- adding -------------------------------------------------------------
def test_add_fills_defaults(cart):
    line = cart.add_item("latte", size="medium")
    assert (line.milk, line.temperature) == ("whole", "hot")
    assert cart.add_item("cold_brew", size="large").temperature == "iced"


def test_identical_add_merges_into_one_line(cart):
    a = cart.add_item("espresso", 2, size="double")
    b = cart.add_item("espresso", 1, size="double")  # "another one of those"
    assert a.line_id == b.line_id and b.quantity == 3 and len(cart.lines) == 1


def test_different_options_make_separate_lines(cart):
    cart.add_item("cappuccino", size="small")
    cart.add_item("cappuccino", size="large")
    assert len(cart.lines) == 2


def test_missing_size_is_a_state_error_with_a_hint(cart):
    e = err(cart.add_item, "latte")
    assert (e.kind, e.code) == ("state", "missing_size")
    assert "small, medium, large" in e.hint


@pytest.mark.parametrize("kwargs,code", [
    (dict(item_id="matcha"), "unknown_item"),
    (dict(item_id="cold_brew", size="small"), "invalid_size"),
    (dict(item_id="croissant", size="large"), "invalid_size"),
    (dict(item_id="americano", size="small", milk="oat"), "invalid_milk"),
    (dict(item_id="cappuccino", size="small", temperature="iced"), "invalid_temperature"),
    (dict(item_id="cold_brew", size="large", temperature="hot"), "invalid_temperature"),
    (dict(item_id="espresso", size="single", modifiers=["vanilla"]), "invalid_modifier"),
    (dict(item_id="latte", size="small", modifiers=["vanilla", "vanilla"]), "duplicate_modifier"),
    (dict(item_id="latte", size="small", quantity=0), "bad_quantity"),
    (dict(item_id="latte", size="small", quantity=21), "bad_quantity"),
])
def test_catalog_rules_reject_invalid_options(cart, kwargs, code):
    e = err(cart.add_item, **kwargs)
    assert (e.kind, e.code) == ("invalid", code)
    assert not cart.lines and cart.version == 0


# ---- modifying / removing -----------------------------------------------
def test_modify_keeps_line_id_and_other_fields(cart):
    l = cart.add_item("latte", size="small")
    m = cart.modify_item(l.line_id, size="large", add_modifiers=["extra_shot"])
    assert m.line_id == l.line_id
    assert (m.size, m.milk, m.modifiers) == ("large", "whole", ("extra_shot",))


def test_modify_validates_resulting_line(cart):
    l = cart.add_item("cappuccino", size="small")
    assert err(cart.modify_item, l.line_id, temperature="iced").code == "invalid_temperature"
    assert cart.lines[l.line_id].temperature == "hot"


def test_modify_remove_modifier_not_present(cart):
    l = cart.add_item("latte", size="small")
    assert err(cart.modify_item, l.line_id, remove_modifiers=["vanilla"]).code == "modifier_not_on_line"


def test_noop_modify_does_not_bump_version(cart):
    l = cart.add_item("latte", size="small")
    v = cart.version
    cart.modify_item(l.line_id, size="small")
    assert cart.version == v


def test_reduce_quantity_vs_remove(cart):
    c = cart.add_item("croissant", 3)
    m = cart.add_item("blueberry_muffin")
    cart.remove_item(m.line_id)
    cart.modify_item(c.line_id, quantity=2)
    assert list(cart.lines) == [c.line_id] and cart.lines[c.line_id].quantity == 2


def test_unknown_line_is_invalid(cart):
    assert (err(cart.remove_item, "L9").kind, err(cart.modify_item, "L9", quantity=1).code) == ("invalid", "line_not_found")


# ---- review / confirm ---------------------------------------------------
def test_confirm_requires_review(cart):
    cart.add_item("cortado")
    assert err(cart.confirm_order).code == "not_reviewed"


def test_review_then_confirm(cart):
    cart.add_item("latte", size="medium", milk="oat")
    cart.add_item("croissant")
    r = cart.review_order()
    assert r["total_cents"] == 885
    assert r["readback"] == "1 medium oat latte and 1 butter croissant. Your total will be $8.85. Is that okay?"
    cart.confirm_order()
    assert cart.phase is Phase.CONFIRMED


def test_change_after_review_requires_new_review(cart):
    l = cart.add_item("mocha", size="medium", temperature="iced")
    cart.review_order()
    cart.modify_item(l.line_id, temperature="hot")  # S15: "it should be hot, not iced"
    assert cart.phase is Phase.ORDERING
    assert err(cart.confirm_order).code == "not_reviewed"
    cart.review_order()
    cart.confirm_order()


def test_empty_order_cannot_be_reviewed(cart):
    assert err(cart.review_order).code == "empty_order"


def test_confirmed_order_is_frozen(cart):
    l = cart.add_item("cortado")
    cart.review_order()
    cart.confirm_order()
    for fn, a in [(cart.add_item, ("cortado",)), (cart.remove_item, (l.line_id,)), (cart.confirm_order, ())]:
        assert err(fn, *a).code == "already_confirmed"


# ---- every recording script's expected cart is buildable and priced right ----
def test_expected_carts_price_correctly(cat, expected_carts):
    for script, exp in expected_carts.items():
        c = Cart(cat)
        for l in exp["lines"]:
            c.add_item(l["item_id"], l.get("quantity", 1), l.get("size"), l.get("milk"),
                       l.get("temperature"), l.get("modifiers", []))
        assert c.total_cents() == exp["total_cents"], script
