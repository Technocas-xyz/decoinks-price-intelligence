"""Price calculations. Sab Decimal mein, float nahi."""
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def d(x):
    return None if x is None else Decimal(str(x))


def discount_percent(reference, effective):
    """(1pc price - tier price) / 1pc price * 100"""
    reference, effective = d(reference), d(effective)
    if not reference or effective is None:
        return None
    return ((reference - effective) / reference * 100).quantize(CENT, ROUND_HALF_UP)


def gross_margin(selling, cost):
    selling, cost = d(selling), d(cost)
    return ((selling - cost) / selling * 100).quantize(CENT, ROUND_HALF_UP)


def target_price(cost, margin_pct):
    """cost / (1 - margin). $2.00 @ 25% -> $2.67 (cents mein upar round)."""
    return (d(cost) / (1 - d(margin_pct) / 100)).quantize(CENT, ROUND_CEILING)


def price_for_qty(price_1pc, qty, tiers, cart_subtotal=None):
    """
    Given qty ke liye best eligible unit price.
    tiers = [{"tier_type", "min_value", "max_value", "unit_price", "discount_pct"}, ...]

    - quantity tier: qty range mein ho to lagega
    - cart_value tier: SIRF jab cart_subtotal diya ho
      (24 pcs select karna = $250 cart nahi hota, isliye guess nahi karte)
    Returns (unit_price, tier_used, note)
    """
    best, used, note = d(price_1pc), None, ""
    for t in tiers:
        if t["tier_type"] == "quantity":
            value = Decimal(qty)
        elif t["tier_type"] == "cart_value":
            if cart_subtotal is None:
                note = "cart-value discount hai — cart total do"
                continue
            value = d(cart_subtotal)
        else:
            continue
        lo, hi = d(t["min_value"]), d(t.get("max_value"))
        if value < lo or (hi is not None and value > hi):
            continue
        if t.get("unit_price") is not None:
            price = d(t["unit_price"])   # site ka dikhaya tier price — dobara discount nahi
        elif t.get("discount_pct") is not None and price_1pc is not None:
            price = (d(price_1pc) * (1 - d(t["discount_pct"]) / 100)).quantize(CENT, ROUND_HALF_UP)
        else:
            continue
        if best is None or price < best:
            best, used = price, t
    return best, used, note
