from cafe_agent.cart import Cart
from cafe_agent.evaluators import FAIL, evaluate
from cafe_agent.timing import closing_line, should_extend, warning_line


def test_warning_depends_on_where_the_order_is(cat):
    c = Cart(cat)
    assert "What can I get you" in warning_line(c)
    c.add_item("mocha", size="medium")
    assert "wrap up your order" in warning_line(c)
    c.review_order()
    assert "sound right" in warning_line(c)
    c.confirm_order()
    assert warning_line(c) is None


def test_only_extend_while_confirming(cat):
    c = Cart(cat)
    c.add_item("cortado")
    assert not should_extend(c)
    c.review_order()
    assert should_extend(c)


def test_closing_line_reads_back_unplaced_order(cat):
    c = Cart(cat)
    assert closing_line(c) == "That's our time for this demo. Thanks for trying it!"
    c.add_item("mocha", size="medium", modifiers=["vanilla"])
    line = closing_line(c)
    assert "couldn't place the order" in line and "1 medium mocha with vanilla syrup" in line and "$6.00" in line
    c.review_order()
    c.confirm_order()
    assert "Your order is in" in closing_line(c)


def test_time_limit_is_named_in_task_completion(sim):
    sim.tool("add_item", item_id="cortado")
    sim.end("time_limit")
    m = evaluate(sim.events).by_key()["task_completion"]
    assert m.status == FAIL and m.summary == "Time limit reached before the order was confirmed"
