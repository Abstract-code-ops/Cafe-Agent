"""What the agent says as the demo time limit approaches. Pure functions so they can be tested."""
from __future__ import annotations

from .cart import Cart, Phase

WARNING_SECONDS = 20  # heads-up this long before the limit
GRACE_SECONDS = 20  # one extension if the customer is confirming when time runs out


def warning_line(cart: Cart, seconds_left: int = WARNING_SECONDS) -> str | None:
    if cart.phase is Phase.CONFIRMED:
        return None
    if not cart.lines:
        return f"Quick heads-up, we have about {seconds_left} seconds left in this demo. What can I get you?"
    if cart.phase is Phase.AWAITING_CONFIRMATION:
        return f"Quick heads-up, about {seconds_left} seconds left. Does that order sound right?"
    return f"Quick heads-up, about {seconds_left} seconds left. Should I wrap up your order?"


def should_extend(cart: Cart) -> bool:
    """Give the customer a little longer if they're in the middle of confirming."""
    return cart.phase is Phase.AWAITING_CONFIRMATION


def closing_line(cart: Cart) -> str:
    if cart.phase is Phase.CONFIRMED:
        return "That's our time. Your order is in. Thanks for trying the demo!"
    if cart.lines:
        return (f"That's our time for this demo, so I couldn't place the order. "
                f"What I had was {cart.readback()} Thanks for trying it!")
    return "That's our time for this demo. Thanks for trying it!"
