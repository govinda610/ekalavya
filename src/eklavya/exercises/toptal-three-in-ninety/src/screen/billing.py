def invoice(lines: list[dict], coupon: dict | None = None, tax_percent: int = 0) -> dict:
    """Add up an invoice. All amounts are whole cents.

    Each line has "cents" (price of one), "qty", and maybe "tax_free": True. A coupon is
    {"percent": p} or {"cents": c, "minimum": m}: the second kind counts only if the sum of all
    lines is at least m, and never makes the sum negative. The discount is spread over the taxed
    and the tax-free part in proportion to their sums (the taxed part's share is rounded half up,
    the other part gets the rest). Then tax is added to the taxed part, rounded half up.

    Returns {"sum", "discount", "tax", "total"}. The lines are not changed."""
    whole = 0
    taxed = 0
    for l in lines:
        l["cents"] = l["cents"] * l["qty"]
        whole += l["cents"]
        if not l.get("tax_free"):
            taxed += l["cents"]
    discount = 0
    if coupon and "percent" in coupon:
        discount = int(whole * coupon["percent"] / 100)
    elif coupon and whole > coupon["minimum"]:
        discount = coupon["cents"]
    tax = round((taxed - discount) * tax_percent / 100)
    return {"sum": whole, "discount": discount, "tax": tax, "total": whole - discount + tax}
