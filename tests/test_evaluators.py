from cafe_agent.evaluators import FAIL, PASS, PENDING, WARN, evaluate


def card(sim, expected=None):
    return evaluate(sim.events, expected=expected).by_key()


def happy_s01(sim):
    sim.agent("Hi! What can I get you?")
    sim.user("Hi, can I get a medium oat latte and a butter croissant, please?")
    sim.tool("add_item", item_id="latte", size="medium", milk="oat")
    sim.tool("add_item", item_id="croissant")
    sim.agent("Got it, a medium oat latte and a butter croissant. Anything else?")
    sim.user("That's it.")
    sim.tool("review_order")
    sim.agent("That's 1 medium oat latte and 1 butter croissant. Your total is $8.85. Is that right?")
    sim.user("Yes, that's right.")
    sim.tool("confirm_order")
    sim.agent("Great, your order is in!")
    return sim


# ---- whole calls ------------------------------------------------------------
def test_clean_call_is_all_green(sim, expected_carts):
    happy_s01(sim).end()
    sc = evaluate(sim.events, expected=expected_carts["S01"])
    assert {m.key: m.status for m in sc.metrics} == dict.fromkeys(sc.by_key(), PASS)
    assert (sc.overall, sc.score, sc.final) == (PASS, 100.0, True)


def test_scores_are_reproducible(sim, expected_carts):
    happy_s01(sim).end()
    a = evaluate(sim.events, expected=expected_carts["S01"]).to_dict()
    b = evaluate(list(sim.events), expected=expected_carts["S01"]).to_dict()
    assert a == b


def test_metrics_start_pending(sim):
    sc = evaluate(sim.events)
    assert sc.overall == PENDING and sc.score is None


def test_metric_update_events_are_ignored(sim):
    happy_s01(sim)
    before = evaluate(sim.events).to_dict()
    sim.log.emit("metric.update", scorecard=before)
    assert evaluate(sim.events).to_dict() == before


# ---- tool correctness -------------------------------------------------------
def test_invalid_tool_call_fails(sim):
    sim.tool("add_item", item_id="pumpkin_spice_latte", size="large")
    m = card(sim)["tool_correctness"]
    assert m.status == FAIL and m.value == 0.0


def test_premature_call_warns(sim):
    sim.tool("add_item", item_id="latte")  # should have asked for a size first
    sim.tool("add_item", item_id="latte", size="medium")
    m = card(sim)["tool_correctness"]
    assert m.status == WARN and m.value == 0.5


def test_no_tool_calls_by_hangup_fails(sim):
    sim.user("hi").end()
    assert card(sim)["tool_correctness"].status == FAIL


# ---- slot accuracy ----------------------------------------------------------
def test_expected_cart_mismatch_fails_with_diff(sim, expected_carts):
    sim.tool("add_item", item_id="latte", size="large", milk="oat")  # should be medium
    sim.tool("add_item", item_id="croissant")
    sim.end()
    m = card(sim, expected_carts["S01"])["slot_accuracy"]
    assert m.status == FAIL
    assert any("missing 1× latte(medium" in d for d in m.details)
    assert any("unexpected 1× latte(large" in d for d in m.details)


def test_expected_cart_waits_for_call_end(sim, expected_carts):
    sim.tool("add_item", item_id="croissant")
    assert card(sim, expected_carts["S01"])["slot_accuracy"].status == PENDING


def test_expected_cart_ignores_line_order_and_defaults(sim):
    sim.tool("add_item", item_id="croissant")
    sim.tool("add_item", item_id="latte", size="medium", milk="whole", temperature="hot")
    sim.end()
    exp = {"lines": [{"item_id": "latte", "size": "medium"}, {"item_id": "croissant"}]}
    assert card(sim, exp)["slot_accuracy"].status == PASS


def test_spoken_change_without_mutation_warns(sim):
    sim.user("A small latte.")
    sim.tool("add_item", item_id="latte", size="small")
    sim.user("Actually, make it large.")
    sim.agent("Sure, a large latte.")  # said it, never changed the cart
    sim.user("That's all.")
    m = card(sim)["slot_accuracy"]
    assert m.status == WARN and "make it large" in m.details[0]


def test_spoken_change_with_mutation_passes(sim):
    sim.user("A small latte.")
    sim.tool("add_item", item_id="latte", size="small")
    sim.user("Actually, make it large.")
    sim.tool("modify_item", line_id="L1", size="large")
    sim.user("That's all.")
    assert card(sim)["slot_accuracy"].status == PASS


def test_last_turn_is_not_judged_until_it_finishes(sim):
    sim.user("A small latte.")
    sim.tool("add_item", item_id="latte", size="small")
    sim.user("Actually, make it large.")  # agent hasn't acted yet
    assert card(sim)["slot_accuracy"].status == PASS


# ---- task completion --------------------------------------------------------
def test_hangup_without_confirm_fails(sim):
    sim.tool("add_item", item_id="cortado")
    sim.end()
    m = card(sim)["task_completion"]
    assert m.status == FAIL and "before the order was confirmed" in m.summary


def test_confirm_without_explicit_yes_warns(sim):
    sim.tool("add_item", item_id="mocha", size="medium", temperature="iced")
    sim.user("Okay, bye!")  # S15
    sim.tool("review_order")
    sim.tool("confirm_order")
    assert card(sim)["task_completion"].status == WARN


def test_in_progress_shows_phase(sim):
    sim.tool("add_item", item_id="cortado")
    sim.tool("review_order")
    m = card(sim)["task_completion"]
    assert m.status == PENDING and "waiting for yes" in m.summary


# ---- faithfulness -----------------------------------------------------------
def test_wrong_total_fails(sim):
    sim.tool("add_item", item_id="latte", size="medium", milk="oat")
    sim.agent("Your total is $4.75.")  # forgot the oat milk
    m = card(sim)["faithfulness"]
    assert m.status == FAIL and "4.75" in m.details[0]


def test_menu_prices_and_line_totals_are_allowed(sim):
    sim.tool("add_item", item_id="espresso", quantity=2, size="double")
    sim.agent("A large latte is $5.25 and oat milk is $0.60. Two doubles come to $7.50.")
    assert card(sim)["faithfulness"].status == PASS


def test_invented_price_fails(sim):
    sim.agent("A matcha would be $5.10.")
    assert card(sim)["faithfulness"].status == FAIL


def test_offering_off_menu_item_fails(sim):
    sim.agent("Sure, one pumpkin spice latte coming up.")
    assert card(sim)["faithfulness"].status == FAIL


def test_declining_off_menu_item_passes(sim):
    sim.agent("Sorry, we don't have matcha. Can I get you a chai latte instead?")
    assert card(sim)["faithfulness"].status == PASS


def test_spoken_dollar_words_are_checked(sim):
    sim.tool("add_item", item_id="cortado")
    sim.agent("Your total is 4 dollars.")
    assert card(sim)["faithfulness"].status == PASS
    sim.agent("Your total is 5 dollars and 20 cents.")
    assert card(sim)["faithfulness"].status == FAIL


# ---- interruption & noise recovery -----------------------------------------
def test_fast_barge_in_passes(sim):
    sim.barge_in("Two medium cappuccinos and a cold—", "Sorry, make the cold brew large.", 1500, 240)
    m = card(sim)["interruption_recovery"]
    assert m.status == PASS and m.value == 240


def test_slow_barge_in_warns_then_fails(sim):
    sim.barge_in("Your order is—", "wait", 1000, 450)
    assert card(sim)["interruption_recovery"].status == WARN
    sim.barge_in("Your order is—", "wait", 1000, 900)
    assert card(sim)["interruption_recovery"].status == FAIL


def test_agent_ignoring_barge_in_is_reported(sim):
    sim.barge_in("Long monologue", "hey", 500, 2500)
    m = card(sim)["interruption_recovery"]
    assert any("kept talking" in d for d in m.details)


def test_empty_transcript_streak_warns(sim):
    sim.tool("add_item", item_id="americano", size="medium")
    for _ in range(3):
        sim.user("")
    m = card(sim)["interruption_recovery"]
    assert m.status == WARN and "streak 3" in m.details[-1]


def test_lost_line_fails(sim):
    sim.tool("add_item", item_id="americano", size="medium")
    sim.log.emit("cart.snapshot", version=99, phase="ordering", lines=[], total_cents=0)  # e.g. a reset bug
    m = card(sim)["interruption_recovery"]
    assert m.status == FAIL and "disappeared" in m.details[0]


def test_removed_line_is_not_lost(sim):
    sim.tool("add_item", item_id="americano", size="medium")
    sim.tool("remove_item", line_id="L1")
    assert card(sim)["interruption_recovery"].status == PASS


def test_okay_after_the_total_counts_as_yes(sim):
    sim.tool("add_item", item_id="americano", size="large")
    sim.user("That's it.")
    sim.tool("review_order")
    sim.agent("1 large Americano. Your total will be $4.25. Is that okay?")
    sim.user("Okay.")
    sim.tool("confirm_order")
    assert card(sim)["task_completion"].status == PASS
