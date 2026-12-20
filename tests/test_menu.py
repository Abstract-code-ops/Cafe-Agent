import re

from cafe_agent.menu import load_catalog, MENU_PATH


def test_catalog_loads_and_validates(cat):
    assert len(cat.items) == 13
    assert cat.default_milk == "whole"


def test_unit_price_adds_milk_and_modifiers(cat):
    assert cat.unit_price("latte", "medium", "oat", []) == 535
    assert cat.unit_price("latte", "large", "whole", ["extra_shot"]) == 625
    assert cat.unit_price("croissant", None, None, []) == 350


def test_multi_size_items_need_a_size(cat):
    assert cat.items["latte"].needs_size
    assert not cat.items["flat_white"].needs_size
    assert not cat.items["croissant"].needs_size


def test_off_menu_terms_never_collide_with_real_items(cat):
    pattern = cat.off_menu_pattern()
    for name in cat.names_and_aliases():
        assert not pattern.search(name), f"off-menu term matches real item {name!r}"


def test_off_menu_pattern_uses_word_boundaries(cat):
    p = cat.off_menu_pattern()
    assert p.search("a matcha latte")
    assert not p.search("chai latte")  # 'tea' is not a term, and no substring hits


def test_keyterms_cover_every_item(cat):
    terms = cat.keyterms()
    for item in cat.items.values():
        assert item.name in terms


def test_prompt_lists_every_item_id_and_price(cat):
    text = cat.render_for_prompt()
    for iid in cat.items:
        assert f"- {iid}:" in text
    assert "$4.75" in text and "$0.60" in text


def test_menu_prices_include_base_and_addons(cat):
    prices = cat.menu_prices()
    assert {300, 475, 350, 60, 100}.issubset(prices)


def test_bad_catalog_is_rejected(tmp_path):
    raw = MENU_PATH.read_text().replace('"default_milk": "whole"', '"default_milk": "goat"')
    bad = tmp_path / "menu.json"
    bad.write_text(raw)
    try:
        load_catalog(bad)
    except ValueError as e:
        assert "default_milk" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_keyterms_include_sizes_and_closing_words(cat):
    terms = cat.keyterms()
    for t in ["small", "medium", "large", "muffin", "that's it"]:
        assert t in terms


def test_off_menu_words_are_keyterms_so_they_are_heard_and_declined(cat):
    assert "matcha" in cat.keyterms()
