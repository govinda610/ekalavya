CURRENCIES = ("USD", "EUR", "INR")


def problems(data, text: str) -> list[str]:
    """Everything wrong with the model's answer `data` for the invoice `text`."""
    if not isinstance(data, dict):
        return ["answer: must be a JSON object"]
    found = _keys(data, ("number", "currency", "lines", "total_cents"), "")
    if "number" in data and not _is_text(data["number"]):
        found.append("number: must be a text")
    if "currency" in data and data["currency"] not in CURRENCIES:
        found.append("currency: must be one of " + ", ".join(CURRENCIES))
    if "total_cents" in data and not _is_int(data["total_cents"], 0):
        found.append("total_cents: must be a whole number of cents")
    lines = data.get("lines")
    if "lines" in data and (not isinstance(lines, list) or not lines):
        found.append("lines: must be a list with at least one line")
    elif lines:
        for i, line in enumerate(lines):
            at = f"lines[{i}]"
            if not isinstance(line, dict):
                found.append(f"{at}: must be an object")
                continue
            found += _keys(line, ("item", "qty", "unit_cents"), at + ".")
            if "item" in line and not _is_text(line["item"]):
                found.append(f"{at}.item: must be a text")
            if "qty" in line and not _is_int(line["qty"], 1):
                found.append(f"{at}.qty: must be a whole number, 1 or more")
            if "unit_cents" in line and not _is_int(line["unit_cents"], 0):
                found.append(f"{at}.unit_cents: must be a whole number of cents")
    if found:
        return found
    total = sum(line["qty"] * line["unit_cents"] for line in lines)
    if total != data["total_cents"]:
        found.append(f"total_cents: the lines add up to {total}, not {data['total_cents']}")
    if data["number"] not in text:
        found.append(f"number: {data['number']!r} is not in the invoice")
    return found


def _keys(data: dict, wanted: tuple, at: str) -> list[str]:
    return ([f"{at}{k}: is missing" for k in wanted if k not in data]
            + [f"{at}{k}: is not a known key" for k in data if k not in wanted])


def _is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_int(value, least: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least
